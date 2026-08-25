from django.core.management.base import BaseCommand

from apps.grammar.models import GrammarExercise, GrammarTopic, MockTest, MockTestQuestion
from apps.vocabulary.models import PackCategory, PartOfSpeech, Word, WordPack

SAMPLE_WORDS = [
    ("Abundant", "/əˈbʌndənt/", "প্রচুর", PartOfSpeech.ADJ, ["plentiful", "ample"], ["scarce"], ["The region has abundant natural resources.", "She has abundant energy in the morning."]),
    ("Acquire", "/əˈkwaɪər/", "অর্জন করা", PartOfSpeech.VERB, ["obtain", "gain"], ["lose"], ["He acquired new skills through practice.", "The company acquired a smaller firm."]),
    ("Adequate", "/ˈædɪkwət/", "যথেষ্ট", PartOfSpeech.ADJ, ["sufficient", "enough"], ["insufficient"], ["The salary is adequate for basic needs.", "We have adequate time to finish."]),
    ("Advocate", "/ˈædvəkeɪt/", "সমর্থন করা", PartOfSpeech.VERB, ["support", "promote"], ["oppose"], ["She advocates for better education.", "They advocate environmental protection."]),
    ("Ambiguous", "/æmˈbɪɡjuəs/", "অস্পষ্ট", PartOfSpeech.ADJ, ["unclear", "vague"], ["clear"], ["The instructions were ambiguous.", "His answer was deliberately ambiguous."]),
    ("Analyze", "/ˈænəlaɪz/", "বিশ্লেষণ করা", PartOfSpeech.VERB, ["examine", "study"], ["ignore"], ["Scientists analyze data carefully.", "Let us analyze the results together."]),
    ("Ancient", "/ˈeɪnʃənt/", "প্রাচীন", PartOfSpeech.ADJ, ["old", "antique"], ["modern"], ["They visited ancient ruins.", "Ancient traditions still survive here."]),
    ("Apparent", "/əˈpærənt/", "স্পষ্ট", PartOfSpeech.ADJ, ["obvious", "evident"], ["hidden"], ["It was apparent that he was tired.", "The reason for delay is apparent."]),
    ("Approach", "/əˈproʊtʃ/", "কাছে আসা", PartOfSpeech.VERB, ["near", "advance"], ["retreat"], ["Winter is approaching quickly.", "We need a new approach to solve this."]),
    ("Arbitrary", "/ˈɑːrbɪtreri/", "খামখেয়ালি", PartOfSpeech.ADJ, ["random", "capricious"], ["reasoned"], ["The decision seemed arbitrary.", "Arbitrary rules frustrate students."]),
    ("Benefit", "/ˈbenɪfɪt/", "উপকার", PartOfSpeech.NOUN, ["advantage", "gain"], ["harm"], ["Exercise has many health benefits.", "The new policy will benefit everyone."]),
    ("Brief", "/briːf/", "সংক্ষিপ্ত", PartOfSpeech.ADJ, ["short", "concise"], ["lengthy"], ["Please give a brief summary.", "We had a brief meeting yesterday."]),
    ("Capacity", "/kəˈpæsəti/", "ধারণক্ষমতা", PartOfSpeech.NOUN, ["ability", "volume"], ["inability"], ["The hall has a capacity of 500.", "She has the capacity to lead."]),
    ("Challenge", "/ˈtʃælɪndʒ/", "চ্যালেঞ্জ", PartOfSpeech.NOUN, ["difficulty", "test"], ["ease"], ["Learning a language is a challenge.", "He accepted the challenge willingly."]),
    ("Coherent", "/koʊˈhɪrənt/", "সুসংগত", PartOfSpeech.ADJ, ["logical", "consistent"], ["confused"], ["She gave a coherent explanation.", "The essay lacks a coherent structure."]),
    ("Comprehensive", "/ˌkɑːmprɪˈhensɪv/", "বিস্তৃত", PartOfSpeech.ADJ, ["thorough", "complete"], ["partial"], ["We need a comprehensive plan.", "The report is comprehensive and detailed."]),
    ("Conclude", "/kənˈkluːd/", "উপসংহার করা", PartOfSpeech.VERB, ["finish", "deduce"], ["begin"], ["Let us conclude the meeting.", "From the evidence, we conclude he is innocent."]),
    ("Conduct", "/ˈkɒndʌkt/", "পরিচালনা করা", PartOfSpeech.VERB, ["manage", "lead"], ["mismanage"], ["She will conduct the interview.", "Good leaders conduct meetings efficiently."]),
    ("Conflict", "/ˈkɒnflɪkt/", "দ্বন্দ্ব", PartOfSpeech.NOUN, ["dispute", "clash"], ["harmony"], ["The conflict was resolved peacefully.", "Internal conflict weakened the team."]),
    ("Consequence", "/ˈkɒnsɪkwəns/", "ফলাফল", PartOfSpeech.NOUN, ["result", "outcome"], ["cause"], ["Every action has a consequence.", "He faced the consequence of his mistake."]),
]

PACK2_WORDS = [
    ("Diverse", "/daɪˈvɜːrs/", "বৈচিত্র্যময়", PartOfSpeech.ADJ, ["varied", "different"], ["uniform"], ["The city has a diverse population.", "We need diverse perspectives on this issue."]),
    ("Efficient", "/ɪˈfɪʃənt/", "দক্ষ", PartOfSpeech.ADJ, ["effective", "productive"], ["inefficient"], ["This method is more efficient.", "An efficient worker saves time."]),
    ("Emphasize", "/ˈemfəsaɪz/", "গুরুত্ব দেওয়া", PartOfSpeech.VERB, ["stress", "highlight"], ["understate"], ["The teacher emphasized key points.", "We must emphasize quality over speed."]),
    ("Enable", "/ɪˈneɪbl/", "সক্ষম করা", PartOfSpeech.VERB, ["allow", "empower"], ["prevent"], ["Technology enables remote work.", "This tool will enable faster learning."]),
    ("Enhance", "/ɪnˈhæns/", "উন্নত করা", PartOfSpeech.VERB, ["improve", "boost"], ["worsen"], ["Reading enhances vocabulary.", "Good lighting enhances the room."]),
    ("Ensure", "/ɪnˈʃʊr/", "নিশ্চিত করা", PartOfSpeech.VERB, ["guarantee", "secure"], ["risk"], ["Please ensure the door is locked.", "We ensure quality at every step."]),
    ("Establish", "/ɪˈstæblɪʃ/", "প্রতিষ্ঠা করা", PartOfSpeech.VERB, ["found", "set up"], ["abolish"], ["They established a new school.", "We must establish clear rules."]),
    ("Evaluate", "/ɪˈvæljueɪt/", "মূল্যায়ন করা", PartOfSpeech.VERB, ["assess", "judge"], ["ignore"], ["Teachers evaluate student progress.", "We need to evaluate all options."]),
    ("Evidence", "/ˈevɪdəns/", "প্রমাণ", PartOfSpeech.NOUN, ["proof", "sign"], ["disproof"], ["There is strong evidence of guilt.", "Scientific evidence supports this claim."]),
    ("Explicit", "/ɪkˈsplɪsɪt/", "স্পষ্ট", PartOfSpeech.ADJ, ["clear", "direct"], ["implicit"], ["She gave explicit instructions.", "The contract contains explicit terms."]),
    ("Flexible", "/ˈfleksɪbl/", "নমনীয়", PartOfSpeech.ADJ, ["adaptable", "elastic"], ["rigid"], ["We need a flexible schedule.", "Rubber is a flexible material."]),
    ("Focus", "/ˈfoʊkəs/", "মনোযোগ", PartOfSpeech.NOUN, ["concentration", "center"], ["distraction"], ["Maintain focus during study.", "The focus of the lesson is grammar."]),
    ("Fundamental", "/ˌfʌndəˈmentl/", "মৌলিক", PartOfSpeech.ADJ, ["basic", "essential"], ["secondary"], ["This is a fundamental principle.", "We covered fundamental concepts today."]),
    ("Generate", "/ˈdʒenəreɪt/", "উৎপাদন করা", PartOfSpeech.VERB, ["produce", "create"], ["destroy"], ["Wind turbines generate electricity.", "Good ideas generate more ideas."]),
    ("Hypothesis", "/haɪˈpɒθəsɪs/", "অনুমান", PartOfSpeech.NOUN, ["theory", "assumption"], ["fact"], ["We tested the hypothesis in lab.", "His hypothesis proved correct."]),
    ("Identify", "/aɪˈdentɪfaɪ/", "শনাক্ত করা", PartOfSpeech.VERB, ["recognize", "detect"], ["overlook"], ["Can you identify this bird?", "We must identify the root cause."]),
    ("Impact", "/ˈɪmpækt/", "প্রভাব", PartOfSpeech.NOUN, ["effect", "influence"], ["insignificance"], ["Climate change has global impact.", "The new law will impact businesses."]),
    ("Implement", "/ˈɪmplɪment/", "বাস্তবায়ন করা", PartOfSpeech.VERB, ["execute", "apply"], ["abandon"], ["We will implement the plan next week.", "Schools implement new policies slowly."]),
    ("Indicate", "/ˈɪndɪkeɪt/", "ইঙ্গিত দেওয়া", PartOfSpeech.VERB, ["show", "suggest"], ["conceal"], ["Data indicates a rising trend.", "Dark clouds indicate rain."]),
    ("Initial", "/ɪˈnɪʃl/", "প্রাথমিক", PartOfSpeech.ADJ, ["first", "beginning"], ["final"], ["The initial results are promising.", "My initial reaction was surprise."]),
]


class Command(BaseCommand):
    help = "Seed sample word packs and grammar topics"

    def handle(self, *args, **options):
        self.stdout.write("Seeding data...")

        pack1, _ = WordPack.objects.get_or_create(
            slug="basic-pack-1",
            defaults={
                "title": "Basic Pack 1",
                "category": PackCategory.BASIC,
                "order": 1,
                "description": "First 20 essential English words for beginners.",
                "unlock_threshold": 60,
            },
        )
        pack2, _ = WordPack.objects.get_or_create(
            slug="basic-pack-2",
            defaults={
                "title": "Basic Pack 2",
                "category": PackCategory.BASIC,
                "order": 2,
                "description": "Next 20 words — unlock by scoring 60%+ on Pack 1.",
                "unlock_threshold": 60,
            },
        )

        self._seed_words(pack1, SAMPLE_WORDS)
        self._seed_words(pack2, PACK2_WORDS)

        topic, _ = GrammarTopic.objects.get_or_create(
            slug="prepositions",
            defaults={
                "title": "Prepositions",
                "order": 1,
                "lesson_markdown": "## Prepositions\n\nPrepositions show relationship between nouns/pronouns and other words.\n\n### Common prepositions\n- **in, on, at** — time and place\n- **by, with, from** — agent and origin\n\n### Example\n> She arrived **at** the station **on** time.",
                "exam_tags": ["hsc", "university_admission"],
            },
        )
        GrammarExercise.objects.get_or_create(
            topic=topic,
            prompt="Choose the correct preposition: He is good ___ mathematics.",
            defaults={
                "options": ["in", "at", "on", "by"],
                "correct_answer": "at",
                "explanation": "We use 'good at' for skills/subjects.",
                "difficulty": "easy",
            },
        )
        GrammarExercise.objects.get_or_create(
            topic=topic,
            prompt="Fill in: The book is ___ the table.",
            defaults={
                "options": ["in", "on", "at", "by"],
                "correct_answer": "on",
                "explanation": "'On' is used for surfaces.",
                "difficulty": "easy",
            },
        )

        mock, _ = MockTest.objects.get_or_create(
            slug="hsc-grammar-mock-1",
            defaults={
                "title": "HSC Grammar Mock Test 1",
                "exam_pattern": "hsc",
                "duration_minutes": 30,
            },
        )
        for i, ex in enumerate(topic.exercises.all(), start=1):
            MockTestQuestion.objects.get_or_create(mock_test=mock, exercise=ex, defaults={"order": i})

        self.stdout.write(self.style.SUCCESS("Seed complete! Sample packs and grammar topic added."))

    def _seed_words(self, pack, word_list):
        for i, (english, pron, meaning, pos, syns, ants, examples) in enumerate(word_list, start=1):
            Word.objects.update_or_create(
                pack=pack,
                english=english,
                defaults={
                    "pronunciation": pron,
                    "bengali_meaning": meaning,
                    "part_of_speech": pos,
                    "synonyms": syns,
                    "antonyms": ants,
                    "example_sentences": examples,
                    "order_in_pack": i,
                },
            )
