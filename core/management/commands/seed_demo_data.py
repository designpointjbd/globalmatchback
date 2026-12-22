from django.core.management.base import BaseCommand
from django.utils import timezone
from django.contrib.auth.hashers import make_password

from core.models import User, Package, Like, Message
from core.views_misc import ensure_packages_seeded


DEMO_PASSWORD = "DemoPass123!"

FEMALE_NAMES = [
    ("Amina Khan", "PK", "Lahore", "Graphic Designer"),
    ("Sofia Martins", "BR", "Sao Paulo", "Product Manager"),
    ("Emily Carter", "US", "Austin", "Nurse"),
    ("Hannah Lee", "CA", "Toronto", "Software Engineer"),
    ("Zara Ahmed", "AE", "Dubai", "Marketing Lead"),
    ("Olivia Brown", "GB", "London", "Teacher"),
    ("Mia Wilson", "US", "Seattle", "UX Researcher"),
    ("Fatima Noor", "PK", "Karachi", "Architect"),
    ("Isabella Rossi", "IT", "Rome", "Chef"),
    ("Chloe Martin", "FR", "Paris", "Photographer"),
    ("Sara Ali", "EG", "Cairo", "Dentist"),
    ("Nora Schmidt", "DE", "Berlin", "Data Analyst"),
    ("Layla Hassan", "SA", "Riyadh", "HR Manager"),
    ("Yuki Tanaka", "JP", "Tokyo", "Illustrator"),
    ("Grace Kim", "KR", "Seoul", "Fashion Buyer"),
    ("Aisha Patel", "IN", "Mumbai", "Journalist"),
    ("Lina Haddad", "LB", "Beirut", "Pharmacist"),
    ("Emma Davis", "AU", "Sydney", "Physiotherapist"),
    ("Mariam Said", "MA", "Casablanca", "Banker"),
    ("Elena Popov", "RO", "Bucharest", "Lawyer"),
    ("Huda Rahman", "BD", "Dhaka", "Teacher"),
    ("Camila Silva", "BR", "Rio de Janeiro", "Interior Designer"),
    ("Zoe Taylor", "NZ", "Auckland", "Veterinarian"),
    ("Noor Alvi", "PK", "Islamabad", "Content Writer"),
    ("Amelia Clark", "IE", "Dublin", "Accountant"),
]

MALE_NAMES = [
    ("Daniel Smith", "GB", "Manchester", "Civil Engineer"),
    ("Ali Raza", "PK", "Islamabad", "Entrepreneur"),
    ("Marcus Johnson", "US", "New York", "Finance Analyst"),
    ("Noah Wilson", "AU", "Sydney", "UX Designer"),
    ("Ahmed Hassan", "EG", "Cairo", "Doctor"),
    ("Lucas Meyer", "DE", "Berlin", "Photographer"),
    ("Omar Khalid", "AE", "Dubai", "Project Manager"),
    ("James Brown", "US", "Chicago", "Software Developer"),
    ("Hassan Ali", "PK", "Lahore", "Business Analyst"),
    ("Mateo Garcia", "ES", "Madrid", "Architect"),
    ("Ethan Lee", "CA", "Vancouver", "Product Designer"),
    ("Yusuf Demir", "TR", "Istanbul", "Mechanical Engineer"),
    ("Ryan Cooper", "GB", "Birmingham", "Teacher"),
    ("Bilal Khan", "PK", "Karachi", "Marketing Manager"),
    ("Leo Martin", "FR", "Lyon", "Chef"),
    ("Adam Nowak", "PL", "Warsaw", "Data Scientist"),
    ("Kenji Sato", "JP", "Osaka", "Game Developer"),
    ("Samuel Green", "US", "Denver", "Pilot"),
    ("Hugo Silva", "PT", "Lisbon", "Civil Engineer"),
    ("Arjun Mehta", "IN", "Delhi", "Consultant"),
    ("Tariq Aziz", "SA", "Jeddah", "Pharmacist"),
    ("Jack Murphy", "IE", "Cork", "Electrician"),
    ("Victor Ivanov", "BG", "Sofia", "Web Developer"),
    ("Faisal Malik", "PK", "Rawalpindi", "Army Officer"),
    ("Nathan Scott", "ZA", "Cape Town", "Accountant"),
]

FEMALE_PHOTOS = [
    "images/brand-women-1.webp", "images/brand-women-2.webp", "images/brand-women-3.webp", "images/brand-women-4.webp",
    "images/face-2.webp", "images/face-6.webp", "images/face-8.webp",
]
MALE_PHOTOS = [
    "images/brand-men-1.webp", "images/brand-men-2.webp", "images/brand-men-3.webp", "images/brand-men-4.webp",
    "images/face-1.webp", "images/face-5.webp", "images/face-7.webp",
]
FEMALE_BIOS = [
    "Coffee, books, and long walks. Looking for someone kind and ambitious.",
    "Weekend hikes and honest conversations. Family means everything to me.",
    "Dog lover, brunch enthusiast, and always planning the next trip.",
    "Building things by day, trying new recipes by night.",
    "Sunsets, sea views, and meaningful connections.",
    "Museums, rainy days, and good tea. Looking for something real.",
    "I love travel, good food, and deep conversations.",
    "Simple life, big dreams, and a warm heart.",
]
MALE_BIOS = [
    "Football, travel, and building a life I'm proud of.",
    "Ambitious, family-oriented, and always learning.",
    "City life, gym mornings, and weekend getaways.",
    "Beach walks, good coffee, and thoughtful design.",
    "Helping people is my passion. Looking for a genuine partner.",
    "Capturing moments and chasing sunsets.",
    "Family first. I value honesty and respect.",
    "Love exploring new places and meeting new people.",
]
TAGS = [
    ["travel", "coffee", "music"], ["hiking", "family", "food"], ["fitness", "movies", "art"],
    ["books", "tea", "nature"], ["photography", "beach", "cooking"], ["tech", "design", "sports"],
    ["faith", "family", "travel"], ["music", "gym", "friends"],
]


class Command(BaseCommand):
    help = "Seed demo male/female profiles for local testing (featured + normal)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo profiles before seeding.")
        parser.add_argument("--count", type=int, default=50, help="Total demo profiles to create (split male/female).")

    def handle(self, *args, **options):
        ensure_packages_seeded()
        packages = {p.code: p for p in Package.objects.all()}
        total = max(10, min(int(options["count"]), 200))
        female_count = total // 2
        male_count = total - female_count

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

        def upsert(i, gender, name, country, city, job):
            nonlocal created, updated
            email = f"demo.{gender}{i}@globalmatch.test"
            photos = (FEMALE_PHOTOS if gender == "female" else MALE_PHOTOS)
            bios = FEMALE_BIOS if gender == "female" else MALE_BIOS
            featured = i <= 6  # first 6 of each gender are featured
            verified = (i % 2 == 0)
            online = (i % 3 == 0)
            age = 22 + ((i * 3) % 16)  # 22-37
            defaults = dict(
                name=name,
                gender=gender,
                age=age,
                country=country,
                language="en",
                city=city,
                job=job,
                bio=bios[(i - 1) % len(bios)],
                hashtags=TAGS[(i - 1) % len(TAGS)],
                photos=[photos[(i - 1) % len(photos)]],
                verified=verified,
                featured=featured,
                suspended=False,
                is_staff=False,
                is_active=True,
                last_active_at=now if online else (now - timezone.timedelta(days=2 + (i % 5))),
            )
            pkg_codes = ["bronze", "silver", "gold", "platinum"]
            if gender == "male":
                pkg = packages.get(pkg_codes[(i - 1) % len(pkg_codes)])
                defaults["package"] = pkg
                defaults["pkg_expires_at"] = now + timezone.timedelta(days=30)
                defaults["likes_left"] = pkg.likes if pkg else 0
                defaults["messages_left"] = pkg.messages if pkg else 0
            else:
                defaults["package"] = None
                defaults["pkg_expires_at"] = None
                defaults["likes_left"] = 9999
                defaults["messages_left"] = 9999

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

        females = []
        for i in range(1, female_count + 1):
            name, country, city, job = FEMALE_NAMES[(i - 1) % len(FEMALE_NAMES)]
            # make names unique after first cycle
            if i > len(FEMALE_NAMES):
                name = f"{name.split()[0]} {name.split()[-1]} {i}"
            females.append(upsert(i, "female", name, country, city, job))

        males = []
        for i in range(1, male_count + 1):
            name, country, city, job = MALE_NAMES[(i - 1) % len(MALE_NAMES)]
            if i > len(MALE_NAMES):
                name = f"{name.split()[0]} {name.split()[-1]} {i}"
            males.append(upsert(i, "male", name, country, city, job))

        # Demo likes/matches for testing.
        likes_pairs = []
        for idx in range(min(8, len(males), len(females))):
            likes_pairs.append((males[idx], females[idx]))
            if idx < 4:
                likes_pairs.append((females[idx], males[idx]))  # mutual matches
        # a few extra likes received
        for idx in range(4, min(10, len(males), len(females))):
            likes_pairs.append((males[idx], females[0]))

        likes_created = 0
        for sender, recipient in likes_pairs:
            if sender.gender == recipient.gender:
                continue
            _, was_created = Like.objects.get_or_create(from_user=sender, to_user=recipient)
            if was_created:
                likes_created += 1

        msg_created = 0
        if males and females and not Message.objects.filter(sender=males[0], recipient=females[0]).exists():
            Message.objects.create(sender=males[0], recipient=females[0], body="Hi! Nice to meet you here.")
            msg_created += 1
        if len(males) > 1 and len(females) > 1 and not Message.objects.filter(sender=females[1], recipient=males[1]).exists():
            Message.objects.create(sender=females[1], recipient=males[1], body="Hello! Thanks for the like.")
            msg_created += 1

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready. Users created: {created}, updated: {updated}, likes created: {likes_created}, messages created: {msg_created}."
        ))
        self.stdout.write(f"Female demo profiles: {len(females)} (featured: {sum(1 for u in females if u.featured)})")
        self.stdout.write(f"Male demo profiles: {len(males)} (featured: {sum(1 for u in males if u.featured)})")
        self.stdout.write(f"Demo password (for demo accounts only): {DEMO_PASSWORD}")
        self.stdout.write("Delete demo accounts later in Django admin by filtering email ends with @globalmatch.test")
