# Generated for the LandingPage model (Django admin-managed SEO landing pages).

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0003_emailsettings_site_identity'),
    ]

    operations = [
        migrations.CreateModel(
            name='LandingPage',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(blank=True, default='', help_text="Short admin-only label, e.g. 'Dating in Italy'. Not shown on the page.", max_length=120)),
                ('slug', models.SlugField(blank=True, help_text='URL name: lowercase letters, numbers and hyphens only, e.g. dating-in-italy. Leave blank to auto-generate from the page name/heading.', max_length=120, unique=True)),
                ('status', models.CharField(choices=[('draft', 'Draft'), ('published', 'Published')], default='draft', help_text='Only Published pages are live at /lp/<slug>.', max_length=16)),
                ('meta_title', models.CharField(help_text='Browser tab title + Google result title. Aim 50-60 characters.', max_length=200)),
                ('meta_description', models.CharField(help_text='Google result snippet. Aim 140-160 characters.', max_length=320)),
                ('keywords', models.JSONField(blank=True, default=list, help_text='JSON list of strings, e.g. ["dating in italy", "meet italian singles"].')),
                ('featured_image', models.CharField(blank=True, default='', help_text='Image path on the site like /images/hero-1.webp, or a full https:// URL. Blank uses /images/hero-1.webp.', max_length=255)),
                ('featured_image_alt', models.CharField(blank=True, default='', help_text='Describe the featured image (accessibility + SEO).', max_length=255)),
                ('h1', models.CharField(help_text='Main heading shown at the top of the page.', max_length=200)),
                ('intro', models.JSONField(blank=True, default=list, help_text='JSON list of paragraph strings, e.g. ["First paragraph...", "Second paragraph..."].')),
                ('features', models.JSONField(blank=True, default=list, help_text='JSON list of sections, e.g. [{"title": "Heading", "text": "Paragraph"}].')),
                ('faqs', models.JSONField(blank=True, default=list, help_text='JSON list of questions, e.g. [{"q": "Question?", "a": "Answer."}]. Also used as FAQ structured data.')),
                ('noindex', models.BooleanField(default=False, help_text='Hide from search engines and the sitemap, but keep the page reachable by link.')),
                ('sort', models.PositiveIntegerField(default=0, help_text='Ordering in the sitemap/API (lower first).')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ['sort', 'slug'],
            },
        ),
    ]
