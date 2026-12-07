# Fields added Dec 2026: status, variant, transmission, engine/body
# numbers, city, owner display preferences, moderation status, timestamps.
#
# Existing (legacy-imported) rows get moderation_status="approved" via a
# one-off default; the field's standing default is "pending" for future
# submissions, restored by the AlterField at the end.

import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('registry', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='car',
            name='status',
            field=models.CharField(choices=[('driving', 'Driving / on the road'), ('project', 'Project / restoration'), ('parts', 'Parts car'), ('scrapped', 'Scrapped / destroyed'), ('sold_abroad', 'Sold / exported'), ('unknown', 'Unknown')], default='unknown', help_text='What state the car is in today, as far as anyone knows.', max_length=20),
        ),
        migrations.AddField(
            model_name='car',
            name='variant',
            field=models.CharField(blank=True, help_text='e.g. "US-spec" or "Euro-spec" for the X1/9.', max_length=100, verbose_name='Market / trim variant'),
        ),
        migrations.AddField(
            model_name='car',
            name='transmission',
            field=models.CharField(choices=[('manual_4', '4-speed manual'), ('manual_5', '5-speed manual'), ('automatic', 'Automatic'), ('other', 'Other'), ('unknown', 'Unknown')], default='unknown', max_length=20),
        ),
        migrations.AddField(
            model_name='car',
            name='engine_number',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='car',
            name='body_number',
            field=models.CharField(blank=True, help_text='Coachbuilder body number (the Bertone number on an X1/9).', max_length=100),
        ),
        migrations.AddField(
            model_name='car',
            name='city',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='car',
            name='show_owner_name',
            field=models.BooleanField(default=True, help_text='Show the owner name on public pages. The legacy registry displayed names, so imported cars keep this on.'),
        ),
        migrations.AddField(
            model_name='car',
            name='show_city',
            field=models.BooleanField(default=False, help_text='Show the city on public pages (state/country still show).'),
        ),
        migrations.AddField(
            model_name='car',
            name='allow_contact',
            field=models.BooleanField(default=False, help_text='Let visitors contact the owner through the site (phase 2).'),
        ),
        migrations.AddField(
            model_name='car',
            name='moderation_status',
            field=models.CharField(choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected')], default='approved', help_text='New submissions start as pending; legacy imports are approved by the importer.', max_length=20),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='car',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='car',
            name='updated_at',
            field=models.DateTimeField(auto_now=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name='car',
            name='moderation_status',
            field=models.CharField(choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected')], default='pending', help_text='New submissions start as pending; legacy imports are approved by the importer.', max_length=20),
        ),
    ]
