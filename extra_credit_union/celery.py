import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'extra_credit_union.settings')

app = Celery('extra_credit_union')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
