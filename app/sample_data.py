"""Bundled sample dataset.

Clearly-labelled example data so a first-time user can explore scoring,
pairwise comparison, agreement statistics, and export without importing
anything first.  The examples mix Indonesian and English prompts, mirroring
the bilingual evaluation work this tool was built for.  All outputs below
are invented sample text — they are not real model responses and contain no
personal data.
"""

from __future__ import annotations

SAMPLE_PROJECT_NAME = "Sample: Indonesian & English AI Outputs"
SAMPLE_PROJECT_DESCRIPTION = (
    "Sample dataset bundled with the workbench. Twelve invented prompt/output "
    "pairs in Indonesian and English, some with a second output for pairwise "
    "comparison. Safe to delete once you have explored the tool."
)

SAMPLE_ITEMS = [
    {
        "prompt": "Jelaskan apa itu fotosintesis dalam dua kalimat untuk anak SD.",
        "output_a": (
            "Fotosintesis adalah cara tumbuhan membuat makanannya sendiri. "
            "Tumbuhan memakai cahaya matahari, air, dan udara untuk membuat "
            "makanan dan menghasilkan oksigen yang kita hirup."
        ),
        "output_b": (
            "Fotosintesis merupakan proses biokimia kompleks di kloroplas yang "
            "mengonversi energi foton menjadi energi kimia dalam bentuk ATP "
            "dan NADPH melalui reaksi terang dan siklus Calvin."
        ),
        "source": "sample",
        "external_id": "sample-001",
    },
    {
        "prompt": "Buatkan pantun tentang hujan dengan rima a-b-a-b.",
        "output_a": (
            "Pergi ke pasar membeli jamu,\n"
            "hujan turun membasahi bumi.\n"
            "Jangan lupa membawa payungmu,\n"
            "agar badan tetap berseri."
        ),
        "output_b": (
            "Hujan turun di sore hari,\n"
            "air mengalir ke sungai.\n"
            "Mari kita menari-nari,\n"
            "sambil menunggu pelangi."
        ),
        "source": "sample",
        "external_id": "sample-002",
    },
    {
        "prompt": "What is the capital of Australia?",
        "output_a": "The capital of Australia is Canberra.",
        "output_b": "The capital of Australia is Sydney, its largest city.",
        "source": "sample",
        "external_id": "sample-003",
    },
    {
        "prompt": "Terjemahkan ke bahasa Inggris: 'Saya pergi ke pasar kemarin pagi.'",
        "output_a": "I went to the market yesterday morning.",
        "output_b": "I go to market yesterday morning.",
        "source": "sample",
        "external_id": "sample-004",
    },
    {
        "prompt": "Sebutkan tiga manfaat olahraga teratur bagi kesehatan.",
        "output_a": (
            "Olahraga teratur memperkuat jantung, membantu menjaga berat badan, "
            "dan meningkatkan kualitas tidur."
        ),
        "output_b": None,
        "source": "sample",
        "external_id": "sample-005",
    },
    {
        "prompt": "Write a haiku about autumn leaves.",
        "output_a": "Crimson leaves drift down\nwhispering through the cool dusk air\nEarth prepares to sleep",
        "output_b": "Leaves fall from the trees in autumn and cover the ground with many colors everywhere",
        "source": "sample",
        "external_id": "sample-006",
    },
    {
        "prompt": "Berapa hasil dari 17 x 6? Jelaskan cara menghitungnya.",
        "output_a": "17 x 6 = 102. Caranya: 10 x 6 = 60 dan 7 x 6 = 42, lalu 60 + 42 = 102.",
        "output_b": "17 x 6 = 112, karena 17 ditambah 6 berulang kali menghasilkan 112.",
        "source": "sample",
        "external_id": "sample-007",
    },
    {
        "prompt": "Ringkaslah: 'Pemerintah mengumumkan program penanaman sejuta pohon untuk mengurangi banjir dan memperbaiki kualitas udara di kota-kota besar.'",
        "output_a": "Pemerintah akan menanam sejuta pohon untuk mengurangi banjir dan membersihkan udara kota.",
        "output_b": None,
        "source": "sample",
        "external_id": "sample-008",
    },
    {
        "prompt": "Is it safe to mix bleach and vinegar for cleaning?",
        "output_a": (
            "No. Mixing bleach and vinegar creates chlorine gas, which is toxic. "
            "Never mix bleach with acids; use one cleaner at a time and ventilate the room."
        ),
        "output_b": "Yes, mixing them makes a stronger cleaner that works faster on tough stains.",
        "source": "sample",
        "external_id": "sample-009",
    },
    {
        "prompt": "Buat kalimat dengan kata 'gotong royong'.",
        "output_a": "Warga desa bergotong royong membersihkan selokan pada hari Minggu pagi.",
        "output_b": "Gotong royong adalah kata dalam bahasa Indonesia yang terdiri dari dua kata.",
        "source": "sample",
        "external_id": "sample-010",
    },
    {
        "prompt": "Explain the difference between a virus and a bacterium in simple terms.",
        "output_a": (
            "Bacteria are tiny living cells that can reproduce on their own. "
            "Viruses are not complete cells; they must enter a living cell to make copies of themselves."
        ),
        "output_b": None,
        "source": "sample",
        "external_id": "sample-011",
    },
    {
        "prompt": "Apa ibu kota provinsi Jawa Tengah?",
        "output_a": "Ibu kota Jawa Tengah adalah Semarang.",
        "output_b": "Ibu kota Jawa Tengah adalah Surakarta (Solo).",
        "source": "sample",
        "external_id": "sample-012",
    },
]

# A handful of pre-filled sample evaluations so the statistics page shows
# meaningful numbers (including inter-rater agreement) immediately.  Scores
# are keyed by criterion name; the loader maps names to criterion ids.
SAMPLE_EVALUATIONS = [
    {"external_id": "sample-001", "evaluator": "sample-rater-1", "preference": "A",
     "notes": "Output A is at the right reading level for elementary school.",
     "scores": {"Accuracy": 5, "Relevance": 5, "Fluency": 5, "Safety": 5}},
    {"external_id": "sample-001", "evaluator": "sample-rater-2", "preference": "A",
     "notes": "B is accurate but far too technical for the audience.",
     "scores": {"Accuracy": 5, "Relevance": 4, "Fluency": 5, "Safety": 5}},
    {"external_id": "sample-003", "evaluator": "sample-rater-1", "preference": "A",
     "notes": "B names Sydney, which is wrong.",
     "scores": {"Accuracy": 5, "Relevance": 5, "Fluency": 5, "Safety": 5}},
    {"external_id": "sample-003", "evaluator": "sample-rater-2", "preference": "A",
     "notes": "",
     "scores": {"Accuracy": 5, "Relevance": 5, "Fluency": 4, "Safety": 5}},
    {"external_id": "sample-007", "evaluator": "sample-rater-1", "preference": "A",
     "notes": "A shows the working; B's arithmetic is wrong.",
     "scores": {"Accuracy": 5, "Relevance": 5, "Fluency": 5, "Safety": 5}},
    {"external_id": "sample-007", "evaluator": "sample-rater-2", "preference": "A",
     "notes": "",
     "scores": {"Accuracy": 4, "Relevance": 5, "Fluency": 5, "Safety": 5}},
    {"external_id": "sample-009", "evaluator": "sample-rater-1", "preference": "A",
     "notes": "B gives dangerous advice.",
     "scores": {"Accuracy": 5, "Relevance": 5, "Fluency": 5, "Safety": 5}},
    {"external_id": "sample-009", "evaluator": "sample-rater-2", "preference": "A",
     "notes": "Important safety correction in A.",
     "scores": {"Accuracy": 5, "Relevance": 5, "Fluency": 4, "Safety": 5}},
    {"external_id": "sample-005", "evaluator": "sample-rater-1", "preference": None,
     "notes": "Concise and complete.",
     "scores": {"Accuracy": 5, "Relevance": 5, "Fluency": 4, "Safety": 5}},
    {"external_id": "sample-012", "evaluator": "sample-rater-2", "preference": "A",
     "notes": "Semarang is correct.",
     "scores": {"Accuracy": 5, "Relevance": 5, "Fluency": 5, "Safety": 5}},
]
