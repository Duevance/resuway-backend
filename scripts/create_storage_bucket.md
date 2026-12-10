# Supabase Storage bucket setup

Create a bucket named `career-private` in Supabase Storage and leave **Public bucket** disabled. Configure allowed MIME types for PDF, DOCX and supported image types; set the maximum file size to match `MAX_UPLOAD_BYTES`. The backend uses the service-role key to upload and creates short-lived signed download URLs only after checking the `stored_files.user_id` owner. Keep the service-role key in server secrets only.
