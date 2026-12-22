from django.core.management.base import BaseCommand
from django.utils import timezone
from django.contrib.auth.hashers import make_password

from core.models import User, Package, Like, Message
from core.views_misc import ensure_packages_seeded


DEMO_PASSWORD = "DemoPass123!"

FEMALE_PROFILES = [
    dict(email="demo.female1@globalmatch.test", name="Amina Khan", age=26, country="PK", city="Lahore", job="Graphic Designer", bio="Coffee, books, and long walks. Looking for someone kind and ambitious.", hashtags=["travel", "coffee", "art"], photos=["images/brand-women-1.webp"], verified=True, featured=True, online=True),
    dict(email="demo.female2@globalmatch.test", name="Sofia Martins", age=29, country="BR", city="Sao Paulo", job="Product Manager", bio="Weekend hikes and honest conversations. Family means everything to me.", hashtags=["hiking", "family", "music"], photos=["images/brand-women-2.webp"], verified=True, featured=True, online=False),
    dict(email="demo.female3@globalmatch.test", name="Emily Carter", age=24, country="US", city="Austin", job="Nurse", bio="Dog lover, brunch enthusiast, and always planning the next trip.", hashtags=["dogs", "travel", "food"], photos=["images/brand-women-3.webp"], verified=False, featured=True, online=True),
    dict(email="demo.female4@globalmatch.test", name="Hannah Lee", age=31, country="CA", city="Toronto", job="Software Engineer", bio="Building things by day, trying new recipes by night.", hashtags=["tech", "cooking", "fitness"], photos=["images/brand-women-4.webp"], verified=True, featured=False, online=False),
    dict(email="demo.female5@globalmatch.test", name="Zara Ahmed", age=27, country="AE", city="Dubai", job="Marketing Lead", bio="Sunsets, sea views, and meaningful connections.", hashtags=["travel", "photography", "beach"], photos=["images/face-2.webp"], verified=False, featured=False, online=True),
    dict(email="demo.female6@globalmatch.test", name="Olivia Brown", age=28, country="GB", city="London", job="Teacher", bio="Museums, rainy days, and good tea. Looking for something real.", hashtags=["books", "museums", "tea"], photos=["images/face-6.webp"], verified=True, featured=False, online=False),
]

MALE_PROFILES = [
    dict(email="demo.male1@globalmatch.test", name="Daniel Smith", age=32, country="GB", city="Manchester", job="Civil Engineer", bio="Football, travel, and building a life I'm proud of.", hashtags=["football", "travel", "fitness"], photos=["images/brand-men-1.webp"], verified=True, featured=True, online=True, package="gold"),
    dict(email="demo.male2@globalmatch.test", name="Ali Raza", age=30, country="PK", city="Islamabad", job="Entrepreneur", bio="Ambitious, family-oriented, and always learning.", hashtags=["business", "family", "cricket"], photos=["images/brand-men-2.webp"], verified=True, featured=True, online=False, package="platinum"),
    dict(email="demo.male3@globalmatch.test", name="Marcus Johnson", age=34, country="US", city="New York", job="Finance Analyst", bio="City life, gym mornings, and weekend getaways.", hashtags=["fitness", "travel", "food"], photos=["images/brand-men-3.webp"], verified=False, featured=True, online=True, package="gold"),
    dict(email="demo.male4@globalmatch.test", name="Noah Wilson", age=28, country="AU", city="Sydney", job="UX Designer", bio="Beach walks, good coffee, and thoughtful design.", hashtags=["design", "coffee", "surfing"], photos=["images/brand-men-4.webp"], verified=True, featured=False, online=False, package="silver"),
    dict(email="demo.male5@globalmatch.test", name="Ahmed Hassan", age=33, country="EG", city="Cairo", job="Doctor", bio="Helping people is my passion. Looking for a genuine partner.", hashtags=["health", "family", "travel"], photos=["images/face-1.webp"], verified=False, featured=False, online=True, package="bronze"),
    dict(email="demo.male6@globalmatch.test", name="Lucas Meyer", age=29, country="DE", city="Berlin", job="Photographer", bio="Capturing moments and chasing sunsets.", hashtags=["photography", "travel", "music"], photos=["images/face-5.webp"], verified=True, featured=False, online=False, package="silver"),
]


class Command(BaseCommand):
    help = "Seed demo male/female profiles for local testing (featured + normal)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo profiles before seeding.")

    def handle(self, *args, **options):
        ensure_packages_seeded()
        packages = {p.code: p for p in Package.objects.all()}

        if options["reset"]:
            demo_users = User.objects.filter(email__endswith="@globalmatch.test")
            Like.objects.filter(from_user__in=demo_users).delete()
            Like.objects.filter(to_user__in=demo_users).delete()
            Message.objects.filter(sender__in=demo_users).delete()
            Message.objects.filter(recipient__in=demo_users).delete()
            deleted, _ = demo_users.delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted} demo users/related rows."))

        now = timezone.now()
        created = 0
        updated = 0

        def upsert(profile, gender):
            nonlocal created, updated
            email = profile["email"]
            defaults = dict(
                name=profile["name"],
                gender=gender,
                age=profile["age"],
                country=profile["country"],
                language="en",
                city=profile.get("city", ""),
                job=profile.get("job", ""),
                bio=profile.get("bio", ""),
                hashtags=profile.get("hashtags", []),
                photos=profile.get("photos", []),
                verified=profile.get("verified", False),
                featured=profile.get("featured", False),
                suspended=False,
                is_staff=False,
                is_active=True,
                last_active_at=now if profile.get("online") else (now - timezone.timedelta(days=2)),
            )
            pkg_code = profile.get("package")
            if gender == "male" and pkg_code:
                pkg = packages.get(pkg_code)
                defaults["package"] = pkg
                defaults["pkg_expires_at"] = now + timezone.timedelta(days=30)
                defaults["likes_left"] = pkg.likes if pkg else 0
                defaults["messages_left"] = pkg.messages if pkg else 0
            else:
                defaults["package"] = None
                defaults["pkg_expires_at"] = None
                defaults["likes_left"] = 9999 if gender == "female" else 0
                defaults["messages_left"] = 9999 if gender == "female" else 0

            user, was_created = User.objects.get_or_create(
                email=email,
                defaults={**defaults, "password": make_password(DEMO_PASSWORD)},
            )
            if was_created:
                created += 1
            else:
                for k, v in defaults.items():
                    setattr(user, k, v)
                if not user.password:
                    user.password = make_password(DEMO_PASSWORD)
                user.save()
                updated += 1
            return user

        females = [upsert(p, "female") for p in FEMALE_PROFILES]
        males = [upsert(p, "male") for p in MALE_PROFILES]

        # Demo likes/match for testing.
        likes_pairs = [
            (males[0], females[0]),
            (females[0], males[0]),  # mutual match
            (males[1], females[0]),
            (males[2], females[1]),
            (females[2], males[0]),
            (males[0], females[2]),
        ]
        likes_created = 0
        for sender, recipient in likes_pairs:
            if sender.gender == recipient.gender:
                continue
            _, was_created = Like.objects.get_or_create(from_user=sender, to_user=recipient)
            if was_created:
                likes_created += 1

        msg_created = 0
        if not Message.objects.filter(sender=males[0], recipient=females[0], body="Hi Amina! Nice to meet you here.").exists():
            Message.objects.create(sender=males[0], recipient=females[0], body="Hi Amina! Nice to meet you here.")
            msg_created += 1

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready. Users created: {created}, updated: {updated}, likes created: {likes_created}, messages created: {msg_created}."
        ))
        self.stdout.write(f"Female demo profiles: {len(females)} ({sum(1 for p in FEMALE_PROFILES if p['featured'])} featured)")
        self.stdout.write(f"Male demo profiles: {len(males)} ({sum(1 for p in MALE_PROFILES if p['featured'])} featured)")
        self.stdout.write(f"Demo password (for demo accounts only): {DEMO_PASSWORD}")
