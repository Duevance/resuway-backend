from io import BytesIO
from xml.sax.saxutils import escape
from html.parser import HTMLParser
import re
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from reportlab.lib.pagesizes import A4, letter, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, KeepTogether, Table, TableStyle, HRFlowable

def _section_lines(content):
    if isinstance(content,str): return [content]
    if not isinstance(content,dict): return [str(content)] if content else []
    lines=[]
    if content.get("text"): lines.extend(str(content["text"]).splitlines())
    for entry in content.get("entries",[]) if isinstance(content.get("entries"),list) else []:
        if not isinstance(entry,dict) or entry.get("enabled") is False: continue
        title=entry.get("title") or entry.get("role") or entry.get("name") or ""
        detail=entry.get("description") or entry.get("text") or ""
        dates=" – ".join(str(x) for x in (entry.get("start"),entry.get("end")) if x)
        line=" — ".join(x for x in [str(title),str(entry.get("subtitle") or ""),dates,str(detail)] if x)
        if line: lines.append(line)
    return lines

def _html_text(html):
    class TextParser(HTMLParser):
        def __init__(self): super().__init__(); self.out=[]; self.lists=[]
        def handle_data(self,data): self.out.append(data)
        def handle_starttag(self,tag,attrs):
            if tag in ("p","div","li","br","h1","h2","h3"): self.out.append("\\n")
    parser=TextParser(); parser.feed(html or "")
    return "".join(parser.out).strip()

def _safe_markup(html):
    class MarkupParser(HTMLParser):
        def __init__(self): super().__init__(); self.out=[]; self.lists=[]
        def handle_data(self,data): self.out.append(escape(data))
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            if tag in ("p","div","h1","h2","h3"): self.out.append("<br/>")
            elif tag in ("ul","ol"): self.lists.append(tag)
            elif tag=="li": self.out.append("<br/>1. " if self.lists and self.lists[-1]=="ol" else "<br/>• ")
            elif tag in ("b","strong"): self.out.append("<b>")
            elif tag in ("i","em"): self.out.append("<i>")
            elif tag=="u": self.out.append("<u>")
            elif tag in ("s","strike"): self.out.append("<strike>")
            elif tag=="br": self.out.append("<br/>")
            elif tag=="a":
                href=attrs.get("href","")
                if href.startswith(("https://","http://")): self.out.append(f'<link href="{escape(href)}" color="blue">')
            elif tag=="font":
                face=attrs.get("face","")
                color=attrs.get("color","")
                size=attrs.get("size","")
                attrs_out=[]
                if face and re.fullmatch(r"[A-Za-z0-9 _-]{1,40}",face):
                    mapped="Times-Roman" if "Georgia" in face or "Times" in face else "Courier" if "Courier" in face else "Helvetica"
                    attrs_out.append(f'name="{mapped}"')
                if color and re.fullmatch(r"#[0-9a-fA-F]{6}",color): attrs_out.append(f'color="{color}"')
                if size.isdigit(): attrs_out.append(f'size="{max(6,min(36,int(size)+8))}"')
                self.out.append("<font "+" ".join(attrs_out)+">" if attrs_out else "<font>")
            elif tag=="span":
                style=attrs.get("style","")
                m=re.search(r"color\s*:\s*(#[0-9a-fA-F]{6})",style)
                if m: self.out.append(f'<font color="{m.group(1)}">')
                if "font-weight:bold" in style: self.out.append("<b>")
                if "font-style:italic" in style: self.out.append("<i>")
                if "text-decoration:underline" in style: self.out.append("<u>")
        def handle_endtag(self,tag):
            if tag in ("b","strong"): self.out.append("</b>")
            elif tag in ("i","em"): self.out.append("</i>")
            elif tag=="u": self.out.append("</u>")
            elif tag in ("s","strike"): self.out.append("</strike>")
            elif tag=="a": self.out.append("</link>")
            elif tag=="font": self.out.append("</font>")
            elif tag in ("ul","ol"):
                if self.lists:self.lists.pop()
            elif tag=="span":
                # close only the supported inline wrappers that may have been opened
                pass
    parser=MarkupParser(); parser.feed(html or "")
    value="".join(parser.out)
    # Paragraph markup must be balanced. Strip malformed/unsupported trailing wrappers defensively.
    for tag in ("b","i","u","strike","font","link"):
        opened=len(re.findall(rf"<{tag}(?:\s|>)",value))
        closed=value.count(f"</{tag}>")
        if opened>closed: value += f"</{tag}>"*(opened-closed)
    return value


def _rgb(hex_value, fallback=(80,64,165)):
    try:
        v=str(hex_value).lstrip("#")
        return tuple(int(v[i:i+2],16) for i in (0,2,4))
    except Exception: return fallback


def _add_rich_docx(target, html, family, default_size):
    from html.parser import HTMLParser
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor
    class RichParser(HTMLParser):
        def __init__(self):
            super().__init__(); self.paragraph=None; self.stack=[]; self.list_stack=[]
        def para(self,style=None):
            if self.paragraph is None: self.paragraph=target.add_paragraph(style=style)
            return self.paragraph
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            if tag in ("p","div","h1","h2","h3","li"):
                self.paragraph=target.add_paragraph(style=("List Bullet" if tag=="li" and self.list_stack and self.list_stack[-1]=="ul" else "List Number" if tag=="li" and self.list_stack else None))
                if tag.startswith("h"): self.stack.append({"bold":True,"size":default_size+2})
                style=attrs.get("style","")
                if "text-align:center" in style: self.paragraph.alignment=WD_ALIGN_PARAGRAPH.CENTER
                elif "text-align:right" in style: self.paragraph.alignment=WD_ALIGN_PARAGRAPH.RIGHT
                elif "text-align:justify" in style: self.paragraph.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
                lm=re.search(r"line-height\s*:\s*(\d+(?:\.\d+)?)",style)
                if lm: self.paragraph.paragraph_format.line_spacing=float(lm.group(1))
                mm=re.search(r"margin-bottom\s*:\s*(\d+(?:\.\d+)?)px",style)
                if mm: self.paragraph.paragraph_format.space_after=Pt(float(mm.group(1))*.72)
            elif tag in ("ul","ol"): self.list_stack.append(tag)
            elif tag=="a":
                href=attrs.get("href","")
                if href.startswith(("https://","http://")): self.stack.append({"href":href,"underline":True,"color":"#0563C1"})
            elif tag in ("b","strong"): self.stack.append({"bold":True})
            elif tag in ("i","em"): self.stack.append({"italic":True})
            elif tag=="u": self.stack.append({"underline":True})
            elif tag in ("s","strike"): self.stack.append({"strike":True})
            elif tag=="font":
                fmt={}
                if attrs.get("face"): fmt["family"]=attrs["face"]
                if attrs.get("color") and re.fullmatch(r"#[0-9a-fA-F]{6}",attrs["color"]): fmt["color"]=attrs["color"]
                if attrs.get("size"):
                    try: fmt["size"]=max(7,min(36,int(attrs["size"])+8))*.72
                    except Exception: pass
                self.stack.append(fmt)
            elif tag=="span":
                st=attrs.get("style",""); fmt={}
                m=re.search(r"color\s*:\s*(#[0-9a-fA-F]{6})",st)
                if m: fmt["color"]=m.group(1)
                m=re.search(r"font-size\s*:\s*(\d+(?:\.\d+)?)px",st)
                if m: fmt["size"]=float(m.group(1))*.72
                if "font-weight:bold" in st: fmt["bold"]=True
                if "font-style:italic" in st: fmt["italic"]=True
                if "text-decoration:underline" in st: fmt["underline"]=True
                self.stack.append(fmt)
            elif tag=="br":
                self.para().add_run().add_break()
        def handle_endtag(self,tag):
            if tag in ("p","div","li","h1","h2","h3"):
                self.paragraph=None
                if tag.startswith("h") and self.stack:self.stack.pop()
            elif tag in ("ul","ol"):
                if self.list_stack:self.list_stack.pop()
            elif tag in ("b","strong","i","em","u","s","strike","span","font","a"):
                if self.stack:self.stack.pop()
        def handle_data(self,data):
            if not data: return
            para=self.para()
            fmt={}
            for item in self.stack: fmt.update(item)
            if fmt.get("href"):
                from docx.opc.constants import RELATIONSHIP_TYPE as RT
                from docx.oxml import OxmlElement
                from docx.oxml.ns import qn
                rel_id=para.part.relate_to(fmt["href"],RT.HYPERLINK,is_external=True)
                hyperlink=OxmlElement("w:hyperlink"); hyperlink.set(qn("r:id"),rel_id)
                r=OxmlElement("w:r"); rPr=OxmlElement("w:rPr")
                color=OxmlElement("w:color"); color.set(qn("w:val"),"0563C1"); rPr.append(color)
                underline=OxmlElement("w:u"); underline.set(qn("w:val"),"single"); rPr.append(underline)
                r.append(rPr); t=OxmlElement("w:t"); t.text=data; r.append(t); hyperlink.append(r); para._p.append(hyperlink)
            else:
                run=para.add_run(data)
                run.bold=fmt.get("bold",False); run.italic=fmt.get("italic",False); run.underline=fmt.get("underline",False); run.font.strike=fmt.get("strike",False)
                run.font.name=fmt.get("family",family)
                run.font.size=Pt(fmt.get("size",default_size))
                if fmt.get("color"):
                    try:
                        c=fmt["color"].lstrip("#"); run.font.color.rgb=RGBColor(int(c[:2],16),int(c[2:4],16),int(c[4:],16))
                    except Exception: pass
    parser=RichParser(); parser.feed(html or "")

def build_docx(title: str, sections: list[dict], design: dict|None=None, subtitle: str="") -> bytes:
    design=design or {}; doc=Document(); sec=doc.sections[0]
    if design.get("orientation")=="landscape": sec.orientation=WD_ORIENT.LANDSCAPE; sec.page_width,sec.page_height=sec.page_height,sec.page_width
    if design.get("pageSize")=="LETTER": sec.page_width=Inches(8.5); sec.page_height=Inches(11)
    else: sec.page_width=Inches(11 if design.get("orientation")=="landscape" else 8.27); sec.page_height=Inches(8.27 if design.get("orientation")=="landscape" else 11.69)
    margin=max(12,min(60,int(design.get("margins",28))))/96
    sec.top_margin=Inches(margin); sec.bottom_margin=Inches(margin); sec.left_margin=Inches(margin); sec.right_margin=Inches(margin)
    family=str(design.get("fontFamily") or "Arial"); template=str(design.get("template") or "modern")
    if template=="technical": family="Courier New"
    if template in ("academic","classic") and not design.get("fontFamily"): family="Georgia"
    size=max(8,min(18,int(design.get("fontSize",13))))*.72
    normal=doc.styles["Normal"]; normal.font.name=family; normal.font.size=Pt(size)
    normal.paragraph_format.space_after=Pt(float(design.get("paragraphSpacing",3)))
    normal.paragraph_format.line_spacing=float(design.get("lineHeight",1.35))
    accent=_rgb(design.get("accentColor"),(81,64,165)); textcolor=_rgb(design.get("textColor"),(41,36,59))
    if design.get("border"):
        sectPr=sec._sectPr
        borders=__import__("docx").oxml.OxmlElement("w:pgBorders")
        borders.set(__import__("docx").oxml.ns.qn("w:offsetFrom"),"page")
        for edge in ("top","left","bottom","right"):
            el=__import__("docx").oxml.OxmlElement(f"w:{edge}")
            el.set(__import__("docx").oxml.ns.qn("w:val"),"single")
            el.set(__import__("docx").oxml.ns.qn("w:sz"),"6")
            el.set(__import__("docx").oxml.ns.qn("w:space"),"18")
            el.set(__import__("docx").oxml.ns.qn("w:color"),"D9D5E6")
            borders.append(el)
        sectPr.append(borders)
    header=sec.header.paragraphs[0]
    if design.get("header"): header.text=str(design["header"])
    footer=sec.footer.paragraphs[0]
    if design.get("footer"): footer.add_run(str(design["footer"])+"   ")
    if design.get("pageNumbers"):
        run=footer.add_run("Page "); fld=__import__("docx").oxml.OxmlElement("w:fldSimple"); fld.set(__import__("docx").oxml.ns.qn("w:instr"),"PAGE"); run._r.addnext(fld)
    titlep=doc.add_paragraph(); titlep.alignment=WD_ALIGN_PARAGRAPH.CENTER if template in ("academic","classic","graduate") else WD_ALIGN_PARAGRAPH.LEFT
    rr=titlep.add_run(title); rr.bold=True; rr.font.name=family; rr.font.size=Pt(size+8); rr.font.color.rgb=RGBColor(*accent)
    if subtitle:
        sp=doc.add_paragraph(); sp.alignment=WD_ALIGN_PARAGRAPH.CENTER; sr=sp.add_run(subtitle); sr.font.name=family; sr.font.size=Pt(size*.8); sr.font.color.rgb=RGBColor(*textcolor)
    def add_section(target, item):
        if item.get("content",{}).get("pageBreakBefore"): target.add_page_break()
        heading=str(item.get("heading","")).strip()
        if heading:
            h=target.add_paragraph(); h.paragraph_format.space_before=Pt(8); r=h.add_run(heading.upper() if template in ("executive","minimal","academic") else heading); r.bold=True; r.font.name=family; r.font.size=Pt(size); r.font.color.rgb=RGBColor(*accent)
            if design.get("divider"):
                pPr=h._p.get_or_add_pPr(); pBdr=__import__("docx").oxml.OxmlElement("w:pBdr"); bottom=__import__("docx").oxml.OxmlElement("w:bottom"); bottom.set(__import__("docx").oxml.ns.qn("w:val"),"single"); bottom.set(__import__("docx").oxml.ns.qn("w:sz"),"4"); bottom.set(__import__("docx").oxml.ns.qn("w:color"),"D9D5E6"); pBdr.append(bottom); pPr.append(pBdr)
        content=item.get("content",{}) or {}
        if content.get("richText"):
            _add_rich_docx(target,content["richText"],family,size)
        for line in _section_lines(content):
            if line.strip(): target.add_paragraph(line.strip())
    if design.get("layout")=="two-column":
        split=(len(sections)+1)//2; left,right=sections[:split],sections[split:]
        table=doc.add_table(rows=1,cols=2); table.alignment=WD_TABLE_ALIGNMENT.CENTER; table.autofit=False
        widths=[Inches(3.0),Inches(3.5)]
        if design.get("orientation")=="landscape": widths=[Inches(4.2),Inches(5.0)]
        table.columns[0].width=widths[0]; table.columns[1].width=widths[1]
        for index,(cell,items) in enumerate(zip(table.rows[0].cells,(left,right))):
            cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.TOP
            cell.width=widths[index]
            tcMar=__import__("docx").oxml.OxmlElement("w:tcMar")
            right_margin=__import__("docx").oxml.OxmlElement("w:right"); right_margin.set(__import__("docx").oxml.ns.qn("w:w"),str(int(float(design.get("columnGap",20))*0.75))); right_margin.set(__import__("docx").oxml.ns.qn("w:type"),"dxa"); tcMar.append(right_margin); cell._tc.get_or_add_tcPr().append(tcMar)
            for item in items: add_section(cell,item)
    else:
        for item in sections: add_section(doc,item)
    out=BytesIO(); doc.save(out); return out.getvalue()

def build_pdf(title: str, sections: list[dict], design: dict|None=None, subtitle: str="") -> bytes:
    design=design or {}; out=BytesIO()
    page=A4 if design.get("pageSize")!="LETTER" else letter
    if design.get("orientation")=="landscape": page=landscape(page)
    margin=max(12,min(60,int(design.get("margins",28))))*0.75
    doc=SimpleDocTemplate(out,pagesize=page,rightMargin=margin,leftMargin=margin,topMargin=margin,bottomMargin=margin,title=title)
    styles=getSampleStyleSheet(); family=str(design.get("fontFamily") or "Helvetica")
    accent=colors.HexColor(str(design.get("accentColor") or "#5140a5")); size=max(8,min(18,int(design.get("fontSize",13))))*.68
    chosen=str(design.get("fontFamily") or "Arial").lower()
    template=str(design.get("template") or "modern")
    if template=="technical": chosen="courier"
    if template in ("academic","classic") and not design.get("fontFamily"): chosen="georgia"
    base_font="Times" if "georgia" in chosen or "times" in chosen else "Courier" if "courier" in chosen else "Helvetica"
    body_font="Times-Roman" if base_font=="Times" else base_font
    title_style=ParagraphStyle("ResumeTitleX",parent=styles["Title"],fontName=base_font+"-Bold",fontSize=size+7,leading=size+10,spaceAfter=10,textColor=accent,alignment=TA_CENTER if template in ("academic","classic","graduate") else TA_LEFT)
    heading_style=ParagraphStyle("ResumeHeadingX",parent=styles["Heading2"],fontName=base_font+"-Bold",fontSize=size*.82,leading=size,spaceBefore=7,spaceAfter=3,textColor=accent,keepWithNext=True)
    body_style=ParagraphStyle("ResumeBodyX",parent=styles["BodyText"],fontName=body_font,fontSize=size*.72,leading=size*.72*float(design.get("lineHeight",1.35)),spaceAfter=float(design.get("paragraphSpacing",3)),textColor=colors.HexColor(str(design.get("textColor") or "#29243b")))
    story=[]
    if design.get("header"): story.append(Paragraph(escape(str(design["header"])),body_style))
    story.append(Paragraph(escape(title),title_style))
    if subtitle: story.append(Paragraph(escape(subtitle),ParagraphStyle("ResumeContactX",parent=body_style,alignment=TA_CENTER,spaceAfter=8)))
    def section_flow(item):
        content=item.get("content",{}) or {}; block=[]
        if content.get("pageBreakBefore"): block.append(PageBreak())
        heading=str(item.get("heading","")).strip()
        if heading: block.append(Paragraph(escape(heading),heading_style))
        if content.get("richText"):
            markup=_safe_markup(content["richText"])
            if markup: block.append(Paragraph(markup,body_style))
        for line in _section_lines(content):
            if line.strip(): block.append(Paragraph(escape(line.strip()).replace("\\n","<br/>"),body_style))
        if design.get("divider") and block:
            block.append(Spacer(1,2)); block.append(HRFlowable(width="100%",thickness=.45,color=colors.HexColor("#D9D5E6"),spaceBefore=1,spaceAfter=3))
        return block
    if design.get("layout")=="two-column":
        split=(len(sections)+1)//2; left,right=sections[:split],sections[split:]
        lflow=[x for item in left for x in section_flow(item)]; rflow=[x for item in right for x in section_flow(item)]
        table=Table([[lflow,rflow]],colWidths=[doc.width*(float(design.get("leftColumnWidth",38))/100),doc.width*(1-float(design.get("leftColumnWidth",38))/100)],hAlign="LEFT")
        table.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),0),("RIGHTPADDING",(0,0),(0,-1),float(design.get("columnGap",20))/2),("LEFTPADDING",(1,0),(1,-1),float(design.get("columnGap",20))/2),("LINEBEFORE",(1,0),(1,-1),.35,colors.lightgrey)]))
        story.append(table)
    else:
        for item in sections: story.extend(section_flow(item))
    if design.get("footer"): story.append(Spacer(1,8)); story.append(Paragraph(escape(str(design["footer"])),body_style))
    def page_footer(canvas,doc_):
        if design.get("pageNumbers") or design.get("border"):
            canvas.saveState()
            if design.get("border"):
                canvas.setStrokeColor(colors.HexColor("#D9D5E6")); canvas.setLineWidth(.6); canvas.rect(margin/2,margin/2,page[0]-margin,page[1]-margin,stroke=1,fill=0)
            if design.get("pageNumbers"):
                canvas.setFont("Helvetica",8); canvas.setFillColor(colors.grey); canvas.drawRightString(page[0]-margin,margin/2,f"Page {doc_.page}")
            canvas.restoreState()
    doc.build(story,onFirstPage=page_footer,onLaterPages=page_footer)
    return out.getvalue()

def extract_resume_text(filename: str, content: bytes) -> str:
    lower=filename.lower()
    if lower.endswith('.pdf'):
        import fitz
        doc=fitz.open(stream=content,filetype='pdf')
        pages=[]
        for page in doc:
            # Keep page boundaries and PDF block reading order instead of flattening
            # the entire document into one long text run.
            blocks=page.get_text('blocks', sort=True)
            page_text='\n'.join(str(block[4]).strip() for block in blocks if len(block)>4 and str(block[4]).strip())
            pages.append(page_text or page.get_text())
        return '\n\n'.join(pages)
    if lower.endswith('.docx'):
        import io
        from docx.text.paragraph import Paragraph
        from docx.table import Table
        doc=Document(io.BytesIO(content)); blocks=[]
        # Walk paragraphs and tables in their actual XML order. This avoids the
        # previous behaviour of appending all table text after all paragraphs.
        for child in doc.element.body.iterchildren():
            tag=child.tag.rsplit('}',1)[-1]
            if tag=='p':
                paragraph=Paragraph(child,doc)
                value=paragraph.text.strip()
                if value:
                    has_numbering=paragraph._p.pPr is not None and paragraph._p.pPr.numPr is not None
                    blocks.append(("• " if has_numbering else "")+value)
            elif tag=='tbl':
                table=Table(child,doc)
                for row in table.rows:
                    cells=[cell.text.strip().replace('\n',' / ') for cell in row.cells]
                    value=' | '.join(x for x in cells if x)
                    if value: blocks.append(value)
        return '\n'.join(blocks)
    return ''
