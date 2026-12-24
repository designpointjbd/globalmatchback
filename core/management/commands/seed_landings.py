"""Seed the current SEO landing pages into the LandingPage table.

Run once after `python manage.py migrate`:
    python manage.py seed_landings

Upserts by slug, so it is safe to re-run. After seeding, manage these
pages in Django admin (Landing pages) - the frontend Worker reads them
from GET /api/landings/.
"""
from django.core.management.base import BaseCommand

from core.models import LandingPage

LANDINGS = [
    {
        "name": "International Dating",
        "slug": "international-dating",
        "sort": 1,
        "meta_title": "International Dating — Meet Singles Worldwide | GlobalMatch",
        "meta_description": "Meet singles from around the world with GlobalMatch. Discover profiles near you or in any country, match, and message your matches. Women join free forever.",
        "keywords": ["international dating", "meet singles abroad", "dating singles worldwide", "cross-cultural dating", "matchmaking app"],
        "featured_image": "/images/hero-1.webp",
        "featured_image_alt": "People from different countries meeting through GlobalMatch international dating",
        "h1": "International Dating: Meet Singles From Around the World",
        "intro": [
            "GlobalMatch is a worldwide matchmaking app for adults who want to meet people beyond their own city or country. Create your profile, discover members near you or anywhere in the world, and start a conversation when you match.",
            "Whether you are curious about other cultures, planning to travel, or simply want a wider choice of people to meet, GlobalMatch makes it easy to discover singles from many countries and languages in one place.",
        ],
        "features": [
            {"title": "Discover members in any country", "text": "Browse profiles near you or filter Discover by country. Your country, language and currency are detected automatically, and you can change them any time."},
            {"title": "Women join free forever", "text": "Women use GlobalMatch free — unlimited likes and messages with matches, and no card is required. Ever."},
            {"title": "Message your matches", "text": "When two people like each other, messaging opens right away. Chat in the app, get to know each other, and decide if you want to meet."},
            {"title": "Safety built in", "text": "Report or block anyone in one tap, and we never ask for gift cards, bank transfers or crypto. Please read our Safety Tips before meeting anyone in person."},
        ],
        "faqs": [
            {"q": "Is GlobalMatch free?", "a": "Yes for women — women join and use GlobalMatch free forever, with unlimited likes and messages and no card required. Men choose a package for likes and messages; see the packages page for details."},
            {"q": "Can I meet people from other countries?", "a": "Yes. GlobalMatch is worldwide. You can discover members near you or filter Discover by country to meet people anywhere in the world."},
            {"q": "Is GlobalMatch only for adults?", "a": "Yes. GlobalMatch is strictly for adults, and creating an account means you agree to our Terms."},
        ],
    },
    {
        "name": "Online Dating",
        "slug": "online-dating",
        "sort": 2,
        "meta_title": "Online Dating for Adults — Match and Chat | GlobalMatch",
        "meta_description": "Start online dating on GlobalMatch: create a free profile, discover people, match when you both like each other, and message your matches. Adults only.",
        "keywords": ["online dating", "dating app", "meet singles online", "adult dating", "matchmaking website"],
        "featured_image": "/images/hero-2.webp",
        "featured_image_alt": "A couple chatting after matching on GlobalMatch online dating",
        "h1": "Online Dating for Adults: Match, Chat, Meet",
        "intro": [
            "GlobalMatch is a matchmaking website where adults meet people from all over the world. Build your profile with photos, tell people a little about yourself, and discover members who match what you are looking for.",
            "Liking is simple: when you and someone else like each other, you have a match — and messaging opens instantly so you can say hello.",
        ],
        "features": [
            {"title": "Complete your profile in minutes", "text": "Add your photos, languages, job and a short bio (and hashtags if you like). A complete profile gets noticed more and matches better."},
            {"title": "Discover people your way", "text": "Search by country, age and more. Prefer photos only, only verified profiles, or only people online now? Filters make Discover yours."},
            {"title": "Chat with your matches", "text": "Mutual likes can message each other. Messages, reactions and read ticks are built in, so conversations feel natural."},
            {"title": "Private and in your control", "text": "Pass on anyone, block anyone, and report profiles in one tap. Your safety comes first — read our Safety Tips before meeting in person."},
        ],
        "faqs": [
            {"q": "How does matching work on GlobalMatch?", "a": "Like profiles in Discover. When someone likes you back, you become a match and messaging opens between you."},
            {"q": "Do I need to pay to join?", "a": "Women join and use GlobalMatch free forever, with unlimited likes and messages. Men unlock likes and messages with a package — see the packages page."},
            {"q": "Who can join GlobalMatch?", "a": "Adults anywhere in the world. GlobalMatch is available in many countries and languages."},
        ],
    },
    {
        "name": "Free Dating for Women",
        "slug": "free-dating-for-women",
        "sort": 3,
        "meta_title": "Free Dating for Women — Unlimited Likes & Messages | GlobalMatch",
        "meta_description": "Dating on GlobalMatch is free for women forever: unlimited likes, unlimited messages with your matches, no card required. Join free and meet singles worldwide.",
        "keywords": ["free dating for women", "dating app free for women", "free matchmaking", "women dating app no card"],
        "featured_image": "/images/hero-3.webp",
        "featured_image_alt": "Woman smiling while using GlobalMatch free dating for women",
        "h1": "Free Dating for Women: No Card, No Limits",
        "intro": [
            "On GlobalMatch, women join and use the app free forever. No payment, no card details, no expiry — just a complete matchmaking app designed for adults who want to meet people from around the world.",
            "Like as many profiles as you like, message your matches without limits, and take your time getting to know someone before you ever meet in person.",
        ],
        "features": [
            {"title": "Unlimited likes and messages", "text": "There is no quota and no countdown for women. Your plan never expires and never asks for a card."},
            {"title": "See who liked you", "text": "Your Likes page shows who already likes you, so you can like back and start chatting with your matches right away."},
            {"title": "You stay in control", "text": "Pass anyone, block anyone, and report profiles in one tap. We never ask for gift cards, bank transfers or crypto — ever."},
            {"title": "Meet people worldwide", "text": "Discover members near you or filter by country, with support for many countries and languages."},
        ],
        "faqs": [
            {"q": "Is GlobalMatch really free for women?", "a": "Yes. Women join and use GlobalMatch free forever — unlimited likes and messages, and no card is required."},
            {"q": "Do men pay on GlobalMatch?", "a": "Men unlock likes and messages with a package. Women always use GlobalMatch free, so matches are never waiting on a payment from you."},
            {"q": "Is GlobalMatch only for adults?", "a": "Yes. GlobalMatch is strictly for adults. Please read our Safety Tips before arranging to meet anyone in person."},
        ],
    },
]


class Command(BaseCommand):
    help = "Create/update the default SEO landing pages (safe to re-run)."

    def handle(self, *args, **options):
        for entry in LANDINGS:
            defaults = {k: v for k, v in entry.items() if k != "slug"}
            defaults["status"] = "published"
            defaults["noindex"] = False
            page = LandingPage.objects.update_or_create(slug=entry["slug"], defaults=defaults)[0]
            self.stdout.write("Landing page ready: /lp/%s" % page.slug)
        self.stdout.write(self.style.SUCCESS("Seeded %s landing page(s)." % len(LANDINGS)))
