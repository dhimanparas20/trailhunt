"""TrailHunt background jobs (Huey + Valkey), in60z tasks/ pattern.

Layout:

* ``tasks.huey_app`` — shared ``RedisHuey`` instance (``REDIS_URL``)
* ``tasks.notifications_tasks`` — web-push delivery + notification sweep
* ``tasks.executing`` — in-flight job tracker (Redis hash, pre/post hooks)
* ``tasks.tasks`` — consumer entry (``huey_consumer tasks.tasks.huey``)
  + helpers: ``get_task_status``, ``stop_task``, ``list_active_jobs``
"""
