import os, django
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
import django
django.setup()
from core.models import User

users = User.objects.all()
print('Total users in Neon:', users.count())

demo = User.objects.filter(email__endswith='@globalmatch.test')
print('Demo users in Neon:', demo.count())

if demo.count() > 0:
    print('Demo users:')
    for u in demo[:5]:
        pkg = u.package.code if u.package else None
        print(f'  {u.email} gender={u.gender} featured={u.featured} age={u.age} pkg={pkg} likes_left={u.likes_left} msgs_left={u.messages_left}')
    print('...')
    for u in demo[-5:]:
        pkg = u.package.code if u.package else None
        print(f'  {u.email} gender={u.gender} featured={u.featured} age={u.age} pkg={pkg} likes_left={u.likes_left} msgs_left={u.messages_left}')
else:
    print('No demo users found')
