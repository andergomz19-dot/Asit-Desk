import os
from threading import Thread

def post_worker_init(worker):
    if all(os.getenv(key) for key in ("MS_TENANT_ID", "MS_CLIENT_ID", "MS_CLIENT_SECRET","DATABASE_URL")):
        from maildesk import run_worker
        Thread(target=run_worker, args=(worker.log,), daemon=True).start()
