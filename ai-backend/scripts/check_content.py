"""Check knowledge articles, role profiles and evaluation questions; exit 1 if anything is invalid.

Run: python scripts/check_content.py
"""

import sys
from collections import Counter
from pathlib import Path

from nasj_ai.assistant_v1.eval_set import load_questions
from nasj_ai.assistant_v1.knowledge import FOLDERS, knowledge_root, load_articles
from nasj_ai.assistant_v1.profiles import load_profiles

root = Path(__file__).resolve().parents[1]
articles, problems = load_articles(knowledge_root())
questions, question_problems = load_questions(root / "evaluation" / "assistant")
problems += question_problems

try:
    profiles = load_profiles()
except ValueError as error:
    problems.append(f"profiles: {error}")
    profiles = {}
for profile in profiles.values():
    for folder in profile.config.knowledge:
        if folder not in FOLDERS:
            problems.append(f"profiles/{profile.name}: unknown knowledge folder '{folder}'")

by_folder = Counter(a.folder for a in articles)
by_status = Counter(a.frontmatter.status for a in articles)
print(f"Articles: {len(articles)}")
for folder in FOLDERS:
    print(f"  {folder}: {by_folder[folder]}")
print("  by status: " + ", ".join(f"{k} {v}" for k, v in sorted(by_status.items())))
print(f"Profiles: {', '.join(p.label for p in profiles.values())}")
print(f"Questions: {len(questions)}")
print(
    "  by kind: "
    + ", ".join(f"{k} {v}" for k, v in sorted(Counter(q.kind for q in questions).items()))
)

for problem in problems:
    print(f"ERROR {problem}")
sys.exit(1 if problems else 0)
