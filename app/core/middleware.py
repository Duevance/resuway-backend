import time, uuid, asyncio
from collections import defaultdict
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from app.core.config import settings

class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self,request,call_next):
        request_id=request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id=request_id
        response=await call_next(request)
        response.headers["X-Request-ID"]=request_id
        return response

class RateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window rate limiter. Redis-backed across workers when configured."""
    _local=defaultdict(list)
    _lock=asyncio.Lock()
    async def dispatch(self,request,call_next):
        if request.url.path in ("/live","/health"): return await call_next(request)
        client=request.client.host if request.client else "unknown"
        key=f"career:rl:{client}:{int(time.time()//60)}"
        try:
            if settings.redis_url:
                import redis.asyncio as redis
                r=redis.from_url(settings.redis_url,decode_responses=True)
                count=await r.incr(key)
                if count==1: await r.expire(key,65)
                await r.aclose()
            else:
                now=time.monotonic()
                async with self._lock:
                    hits=[x for x in self._local[client] if now-x<60]
                    hits.append(now); self._local[client]=hits; count=len(hits)
            if count>settings.rate_limit_per_minute:
                return JSONResponse(status_code=429,content={"message":"Rate limit exceeded","fieldErrors":{}},headers={"Retry-After":"60"})
        except Exception:
            # Do not turn Redis outages into an API outage; local fallback remains bounded.
            now=time.monotonic()
            async with self._lock:
                hits=[x for x in self._local[client] if now-x<60]; hits.append(now); self._local[client]=hits; count=len(hits)
            if count>settings.rate_limit_per_minute:
                return JSONResponse(status_code=429,content={"message":"Rate limit exceeded","fieldErrors":{}},headers={"Retry-After":"60"})
        return await call_next(request)
