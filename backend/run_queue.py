# Manual smoke test: copies ml_engine/input/{content,style}.jpg into local
# storage, queues a public job on the running Celery worker and waits.
import os
from app.storage import save_stream, resolve_key
from celery_worker import generate_art_task

base_dir = os.path.abspath("ml_engine")

with open(os.path.join(base_dir, "input", "content.jpg"), "rb") as f:
    content_key = save_stream(f, "temp-public/content", "jpg")
with open(os.path.join(base_dir, "input", "style.jpg"), "rb") as f:
    style_key = save_stream(f, "temp-public/style", "jpg")

print("🚀 Sending job to Celery Worker...")

task = generate_art_task.delay(content_key, style_key, is_public=True)

print(f"✅ Job Sent! Task ID: {task.id}")
print("Waiting for result...")

result = task.get()

print("🎉 Result received from worker:")
print(result)
if result.get("result_key"):
    print(f"Output file: {resolve_key(result['result_key'])}")
