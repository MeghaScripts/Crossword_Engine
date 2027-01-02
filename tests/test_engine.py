"""Offline tests with a fake model and invented news:  python -m unittest -v"""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import llm
from check_puzzle import check
from engine import candidates, grid, learner, news, player
from engine.util import ROOT, read_json, write_json
import evaluate
import run_final
import run_loop

# Invented test data, never used outside tests.
FAKE = {
    "sports": ["wicket", "medal", "striker", "coach", "final", "trophy", "sprint", "umpire"],
    "entertainment": ["trailer", "album", "actor", "singer", "movie", "concert", "sequel", "drama"],
    "current_affairs": ["budget", "merger", "senate", "tariff", "chip", "court", "market", "treaty"],
    "other": ["comet", "glacier", "recipe", "orchid"],
}


def fake_articles(day: str) -> list[dict]:
    return [{"title": f"{topic} story {i} about the {word}" if i % 2 else f"{topic} story {i} today",
             "body": f"Officials discussed the {word} on Tuesday. Nothing else happened.",
             "url": f"https://example.com/{day}/{topic}/{i}", "topic": topic,
             "published_date": day}
            for topic, words in FAKE.items() for i, word in enumerate(words)]


def fake_llm(role, system, prompt, temperature=0.0, salt="", tries=3, expect=""):
    if role == "REFLECTION_MODEL":
        return {"changes": [{"param": "headline_words", "delta": 1,
                             "reason": "test", "evidence": "test"}]}
    if role == "PLAYER_MODEL":
        flat = [w for words in FAKE.values() for w in words]
        answers = []
        for word_id, clue in re.findall(r"^(\d+[AD]) \(\d+\) \S+: (.*)$", prompt, re.M):
            number = int(re.search(r"item (\d+)", clue).group(1))
            answers.append({"id": word_id, "guess": flat[number] if number % 4 else ""})
        return {"answers": answers}
    if "review" in system:
        flat = [w for words in FAKE.values() for w in words]
        return {"reviews": [{"index": int(i), "your_answer": flat[int(n)],
                             **dict.fromkeys(candidates.QUALITIES, True)}
                            for i, n in re.findall(r"^(\d+)\. article .*item (\d+)$", prompt, re.M)]}
    out = []
    for i, block in enumerate(prompt.split("\n\n[")[0:]):
        match = re.search(r"Officials discussed the (\w+) on Tuesday", block)
        if match:
            flat = [w for words in FAKE.values() for w in words]
            out.append({"answer": match.group(1).upper(), "article": flat.index(match.group(1)),
                        "clue": f"Talked about, item {flat.index(match.group(1))}",
                        "evidence": f"Officials discussed the {match.group(1)} on Tuesday.",
                        "difficulty": "medium"})
    return {"candidates": out}


class CandidateTests(unittest.TestCase):
    day = "2026-12-01"

    def raw(self, **change):
        return {"answer": "WICKET", "clue": "It fell late", "article": 0,
                "evidence": "Officials discussed the wicket on Tuesday.", **change}

    def reason(self, **change):
        return candidates.check(self.raw(**change), fake_articles(self.day), self.day, set())[1]

    def test_rules(self):
        self.assertEqual(self.reason(), "")
        self.assertIn("gives away", self.reason(clue="A wicket-keeper's prize"))
        self.assertEqual(self.reason(evidence="A wicket fell."), "")  # repaired from the article
        self.assertIn("evidence", self.reason(answer="ZEBRA", evidence="A zebra fell."))
        self.assertEqual(self.reason(article="sports story 0 today"), "")
        self.assertIn("whole word", self.reason(answer="WICK"))
        self.assertIn("3-9", self.reason(answer="AB"))

    def test_other_part_of_name_is_rejected(self):
        gives = candidates.gives_other_name
        evidence = "Critics said Sam Altman is eerily played."
        self.assertTrue(gives("ALTMAN", "Sam is eerily played in Artificial.", evidence))
        self.assertTrue(gives("SAM", "What is the first name of the boss Altman?", evidence))
        self.assertFalse(gives("ALTMAN", "What is the surname of the OpenAI boss?", evidence))
        self.assertFalse(gives("ARTETA", "What is the surname of the Arsenal manager?",
                               "The Arsenal manager, Arteta, spoke."))

    def test_unfair_clues_are_rejected(self):
        for clue in ("Item found after his death", "Where did a strike kill seven?",
                     "Surname of the late Aliens star", "Where was the fatal emergency?"):
            self.assertIn("death", self.reason(clue=clue), clue)
        self.assertEqual(self.reason(clue="It fell late on Friday"), "")
        self.assertIn("vague", self.reason(clue="Player named in the cricket article"))
        self.assertIn("more than one", self.reason(clue="Name one of two items"))
        articles = fake_articles(self.day)
        articles[0]["title"] = "A view from a reader | Letter"
        self.assertIn("letter", candidates.check(self.raw(), articles, self.day, set())[1])
        articles[0]["title"] = "Flow at Christmas | Brief letters"
        self.assertIn("letter", candidates.check(self.raw(), articles, self.day, set())[1])
        self.assertEqual(self.reason(article="[0]"), "")
        self.assertEqual(self.reason(article="[0] (sports) Some headline"), "")

    def test_diagnosis_and_crossings(self):
        yes = {"solved": True}
        no = {"solved": False}
        results = {"sports_fan": no, "entertainment_fan": yes, "current_affairs_fan": yes}
        self.assertIn("clue problem", learner.diagnose("sports", results)["diagnosis"])
        self.assertEqual(learner.diagnose("other", dict.fromkeys(results, yes))
                         ["observed_difficulty"], "easy")
        placed = [{"answer": "CAT", "row": 0, "col": 0, "direction": "across"},
                  {"answer": "COW", "row": 0, "col": 0, "direction": "down"}]
        self.assertEqual(grid.crossings(placed), 1)

    def test_grounded_player_only_uses_shown_words(self):
        words = [{"id": "1A", "answer": "WICKET", "clue": "x", "row": 1, "col": 1,
                  "direction": "across"}]
        reply = {"answers": [{"id": "1A", "guess": "WICKET"}]}
        shown = [{"title": "Rain stops play", "body": "", "topic": "sports"}]
        reply["answers"][0]["evidence"] = "Rain stops play"
        with mock.patch.object(llm, "ask_json", return_value=reply):
            self.assertEqual(player.play("sports_fan", words, shown)["words_solved"], 1)
            self.assertEqual(player.play("sports_fan", words, shown,
                                         grounded=True)["words_solved"], 0)

    def test_name_parts_and_vague_clues(self):
        self.assertTrue(candidates.in_longer_name("REAL", "He will join Real Madrid."))
        self.assertFalse(candidates.in_longer_name("SPAIN", "Prices stayed low in Spain."))
        self.assertIn("vague", self.reason(clue="It opened the series"))

    def test_article_only_needs_a_real_quote(self):
        seen = " RAIN STOPS PLAY AT THE WICKET "
        self.assertTrue(player._supported("WICKET", "Rain stops play at the wicket", seen))
        self.assertFalse(player._supported("WICKET", "The wicket fell", seen))

    def test_wrong_date(self):
        self.assertIn("date", candidates.check(
            self.raw(), fake_articles("2026-11-01"), self.day, set())[1])

    def test_old_stories_are_dropped(self):
        base = fake_articles(self.day)[0]
        old = dict(base, url="https://x/culture/2026/nov/27/a")
        next_day = dict(base, url="https://x/media/2026/dec/02/b", title="other")
        self.assertEqual(news.clean([old, next_day], self.day), [next_day])

    def test_news_dedupe_and_date(self):
        items = fake_articles(self.day)
        stale = dict(items[0], url="x", title="y", published_date="2026-01-01")
        self.assertEqual(len(news.clean(items + [items[0], stale], self.day)), len(items))


class ReviewTests(unittest.TestCase):
    good = [{"answer": "WICKET", "clue": "c", "article": 0,
             "evidence": "Officials discussed the wicket on Tuesday."}]

    def verdict(self, **change):
        base = {"index": 0, "your_answer": "wicket", **dict.fromkeys(candidates.QUALITIES, True)}
        with mock.patch.object(llm, "ask_json",
                               return_value={"reviews": [{**base, **change}]}) as model:
            bad = candidates.review(self.good, fake_articles("2026-12-01"), "")
        self.assertNotIn("WICKET", model.call_args.args[2].split("CLUES")[1])
        return bad

    def test_blind_review(self):
        self.assertEqual(self.verdict(), {})
        self.assertIn("solved blind", self.verdict(your_answer="MEDAL")[0])
        self.assertIn("supported", self.verdict(supported=False)[0])
        self.assertIn("fun", self.verdict(fun="yes")[0])
        self.assertIn("no verdict", self.verdict(index=5)[0])
        self.assertEqual(self.verdict(index="0"), {})
        self.assertEqual(self.verdict(index=None), {})  # a complete list, read in order


class FunTests(unittest.TestCase):
    def test_headline_copies_and_too_many_names(self):
        title = "Town votes to give bees legal rights today"
        self.assertTrue(candidates.copies_headline("Which town votes to give bees legal rights?", title))
        self.assertFalse(candidates.copies_headline("Which insects may soon win rights?", title))
        named = [{"answer": w, "clue": "What is the surname?"} for w in ("AAA", "BBB", "CCC", "DDD")]
        self.assertTrue(grid.clashes({"answer": "EEE", "clue": "Their surname?"}, named))
        self.assertFalse(grid.clashes({"answer": "EEE", "clue": "Which insect?"}, named))


class SameNameTests(unittest.TestCase):
    def test_first_and_surname_are_not_both_used(self):
        idris = {"answer": "IDRIS", "clue": "First name?", "title": "Friends Idris Elba and the King"}
        self.assertTrue(grid.clashes({"answer": "ELBA", "clue": "Surname?"}, [idris]))
        self.assertFalse(grid.clashes({"answer": "KING", "clue": "Who?"}, [idris]))


class GridTests(unittest.TestCase):
    def test_giveaway_and_same_story_words_are_not_combined(self):
        hull = {"answer": "HULL", "clue": "Where did Egan score?", "article": 1}
        egan = {"answer": "EGAN", "clue": "Who scored?", "article": 2}
        self.assertTrue(grid.clashes(egan, [hull]))
        self.assertTrue(grid.clashes({"answer": "C", "article": 1}, [hull, hull]))
        self.assertFalse(grid.clashes({"answer": "TAX", "clue": "x", "article": 3}, [hull]))

    def test_grid_passes_official_checker(self):
        sample = read_json(ROOT / "sample_puzzle.json")
        cands = [{"answer": w["answer"], "clue": w["clue"], "topic": w["topic"],
                  "difficulty": "medium", "visibility": "body", "title": "t",
                  "url": "https://example.com", "published_date": sample["news_date"]}
                 for w in sample["words"]]
        strategy = read_json(ROOT / "config" / "strategy.json")
        rows, words = grid.layout(grid.build(cands, strategy, restarts=4000))
        sample.update(grid=rows, words=words, plays=[
            {"persona": p, "attempts": [], "gave_up": False, "words_solved": 0}
            for p in player.PERSONAS])
        self.assertEqual(check(sample), [])

    def test_no_side_by_side_words(self):
        cells = {}
        grid._place(cells, "CAT", 0, 0, "across")
        self.assertEqual(grid.can_place(cells, "DOG", 1, 0, "across"), 0)


class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.words = read_json(ROOT / "sample_puzzle.json")["words"]

    def test_view_has_no_answers(self):
        view = json.dumps(player.public_view(self.words, {}, set()))
        for word in self.words:
            self.assertNotIn(word["answer"], view)
        self.assertNotIn("source", view)

    def test_access_and_miss_limit(self):
        articles = [{"title": "Film news", "topic": "entertainment", "body": "SECRETBODY zebra"}]
        for name, (topic, limit) in player.PERSONAS.items():
            with mock.patch.object(llm, "ask_json", return_value={"answers": []}) as model:
                play = player.play(name, self.words, articles)
            self.assertEqual((len(play["attempts"]), play["gave_up"]), (limit, True))
            prompt = model.call_args.args[2]
            self.assertIn("Film news", prompt)
            self.assertEqual("SECRETBODY" in prompt, topic == "entertainment")

    def test_one_call_when_all_guesses_fit(self):
        reply = {"answers": [{"id": w["id"], "guess": w["answer"]} for w in self.words]}
        with mock.patch.object(llm, "ask_json", return_value=reply) as model:
            play = player.play("sports_fan", self.words, [])
        self.assertEqual((play["words_solved"], model.call_count), (8, 1))


class RegressionTests(unittest.TestCase):
    def test_sections_are_balanced(self):
        def get(params, tries=4):
            return [{"type": "article", "webTitle": f"{params['section']} {i}",
                     "webUrl": f"{params['section']}/{i}", "fields": {"bodyText": "x" * 500},
                     "webPublicationDate": "2026-12-01T00:00:00Z"} for i in range(15)]
        with mock.patch.object(news, "_get", get), mock.patch.object(news.time, "sleep"), \
                mock.patch.dict(os.environ, {"GUARDIAN_API_KEY": "k"}):
            got = news._fetch_guardian("2026-12-01")
        for topic, sections in news.SECTIONS.items():
            mine = [a["title"].split()[0] for a in got if a["topic"] == topic]
            self.assertEqual(len(mine), news.PER_TOPIC[topic])
            counts = [mine.count(s) for s in sections]
            self.assertLessEqual(max(counts) - min(counts), 1)

    def test_creator_is_told_the_strategy(self):
        strategy = read_json(ROOT / "config" / "strategy.json")
        with mock.patch.object(llm, "ask_json", return_value={"candidates": []}) as model:
            candidates.propose([], "2026-12-01", strategy, 1, set())
        for value in ("topic_mix", "difficulty"):
            self.assertIn(str(strategy[value]), model.call_args.args[2])

    def test_malformed_changes_are_ignored(self):
        strategy = read_json(ROOT / "config" / "strategy.json")
        bad = [{"param": ["x"]}, {"param": "topic_mix", "from": [], "to": {}}, 5]
        self.assertEqual(learner.apply(strategy, bad), (strategy, []))


class DiagnosisTests(unittest.TestCase):
    def test_missed_clues_lead_to_a_rule(self):
        row = {"diagnosis": "possible clue problem: x", "clue": "q", "mentions": 3}
        strategy = read_json(ROOT / "config" / "strategy.json")
        new, applied = learner.apply(strategy, learner.diagnosis_changes([row, row]))
        self.assertEqual(applied[0]["param"], "add_rule")
        self.assertEqual(learner.diagnosis_changes([row]), [])


class LearnerTests(unittest.TestCase):
    def test_bounded_updates(self):
        strategy = read_json(ROOT / "config" / "strategy.json")
        new, applied = learner.apply(strategy, [
            {"param": "headline_words", "delta": 5, "reason": "t", "evidence": "t"},
            {"param": "topic_mix", "from": "other", "to": "sports", "reason": "t", "evidence": "t"},
            {"param": "topic_mix", "from": "sports", "to": "other", "reason": "t", "evidence": "t"}])
        self.assertEqual(sum(new["topic_mix"].values()), 8)
        self.assertEqual(len(applied), 1)

    def test_changes_need_reason_and_evidence(self):
        strategy = read_json(ROOT / "config" / "strategy.json")
        for change in ({"param": "headline_words", "delta": 1},
                       {"param": "headline_words", "delta": 1, "reason": "t", "evidence": " "},
                       {"param": "drop_rule", "index": True, "reason": "t", "evidence": "t"}):
            self.assertEqual(learner.apply(strategy, [change]), (strategy, []))

    def test_loss_penalises_worst_persona(self):
        def plays(*n):
            return [{"persona": p, "words_solved": s} for p, s in zip(player.PERSONAS, n)]
        self.assertGreater(learner.metrics(plays(5, 5, 2))["loss"],
                           learner.metrics(plays(4, 4, 4))["loss"])


class CombineTests(unittest.TestCase):
    def test_easy_and_hard_do_not_cancel(self):
        def score(n):
            return learner.metrics([{"persona": p, "words_solved": n} for p in player.PERSONAS])
        both = learner.combine([score(8), score(3)])
        self.assertEqual(both["solved"]["sports_fan"], 5.5)
        self.assertEqual(both["in_target"], 0)
        self.assertGreater(both["loss"], 0)


class MemoryTests(unittest.TestCase):
    def test_failed_strategy_is_not_tried_again(self):
        best = read_json(ROOT / "config" / "strategy.json")
        change = {"param": "headline_words", "delta": 1, "reason": "t", "evidence": "t"}
        worse, _ = learner.apply(best, [change])
        score = {"solved": dict.fromkeys(player.PERSONAS, 8), "in_target": 0, "loss": 3.75}
        with mock.patch.object(llm, "ask_json", return_value={"changes": [change]}) as model, \
                mock.patch.object(learner, "rule_changes", return_value=[]):
            out = learner.reflect(best, score, [], failed=[worse])
        self.assertEqual((out["changes"], out["strategy_after"]), ([], best))
        # the model is shown exactly the strategy its changes will be applied to
        self.assertEqual(json.loads(model.call_args.args[2])["strategy_to_change"], best)


class EndToEndTests(unittest.TestCase):
    def test_loop_resume_evaluate_final(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(llm, "ask_json", side_effect=fake_llm) as model, \
                mock.patch.object(news, "get_news", side_effect=fake_articles):
            out = Path(folder)
            dates = [f"2026-12-0{i}" for i in range(1, 6)]
            self.assertEqual(len(run_loop.run(dates, out)), 5)
            self.assertTrue((out / "puzzles" / "round-5-2.json").exists())
            calls = model.call_count
            run_loop.run(dates, out)
            self.assertEqual(model.call_count, calls, "resume must not call the model")
            final = read_json(out / "final_strategy.json")
            final["strategy"]["target_length"] += 1  # force a real comparison
            write_json(out / "final_strategy.json", final)
            report = evaluate.run(["2026-12-06"], 2, out)
            self.assertEqual(set(report["results"]), {"baseline", "learned"})
            self.assertEqual(list(report["loss_gain_by_date"]), ["2026-12-06"])
            run_final.run(["2026-12-07", "2026-12-08", "2026-12-09"], out)
            for i in range(1, 4):
                self.assertEqual(check(read_json(out / f"final-{i}.json")), [])


class CacheTests(unittest.TestCase):
    def test_only_usable_replies_are_cached(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {"CACHE_DIR": folder, "PLAYER_MODEL": "ollama:x:1b"}), \
                mock.patch.dict(llm.PROVIDERS, {"ollama": mock.Mock(side_effect=[
                    '{"a": null}', '{"a": [1]}'])}):
            for _ in range(2):
                self.assertEqual(llm.ask_json("PLAYER_MODEL", "s", "p", expect="a"), {"a": [1]})
            self.assertEqual(llm.PROVIDERS["ollama"].call_count, 2)


if __name__ == "__main__":
    unittest.main()
