"""Пам'ять: факти про людину, минулі розмови й вивчені формулювання. Усе лежить на цьому комп'ютері звичайним текстом."""
import collections, datetime as dt, json, logging, math, re, threading, time, uuid
from rapidfuzz import fuzz
from . import paths
from .matcher import fold, normalize
from .uktext import clean

log = logging.getLogger("jarvis.memory")
STOP = set("а або але б би бо був була були було бути в вам вас ваш ви від він вона вони воно все всі г де для до дуже є ж же з за зі і із її їх й його йому коли ли мене мені ми мій мною моя моє мої на над нас не нема ні ну о об один от ось по при про та так там те ти то тобі той ту тут у хто це цей ці чи що щоб я як яка який які скажи знаєш можеш".split())
SECRET = re.compile(r"парол|пін[- ]?код|\bcvv\b|\d(?:[ -]?\d){11,}", re.I)      # такого не запам'ятовуємо ніколи


def stems(text):
    """Українські слова змінюють закінчення, тому порівнюємо початки."""
    return {fold(w)[:5] for w in clean(text).split() if len(w) > 2 and w not in STOP}


class Memory:
    def __init__(self, path=None, talks=None):
        self.path, self.talks_path = path or paths.ROAMING / "memory.json", talks or paths.ROAMING / "talks.jsonl"
        raw = paths.read_json(self.path, {})
        raw = raw if isinstance(raw, dict) else {}
        self.facts = [f for f in raw.get("facts", []) if isinstance(f, dict) and f.get("text")]
        self.phrases = [p for p in raw.get("phrases", []) if isinstance(p, dict) and p.get("said") and p.get("does")]
        self.studied = raw.get("studied") if isinstance(raw.get("studied"), (int, float)) else 0.0      # до якого часу розмови вже перечитано
        self.lock = threading.RLock()
        self.talks = self._load_talks()

    def _save(self):
        paths.write_json(self.path, {"facts": self.facts, "phrases": self.phrases, "studied": self.studied})

    # ----- факти -----
    def add(self, text, source="сказано"):
        """-> факт або None, якщо таке вже відомо чи це секрет"""
        text = re.sub(r"\s+", " ", text).strip(" .\n")[:200]
        if len(text) < 4 or SECRET.search(text):
            return None
        with self.lock:
            for f in self.facts:
                if fuzz.ratio(fold(clean(f["text"])), fold(clean(text))) >= 90:
                    return None
            fact = {"id": uuid.uuid4().hex[:8], "text": text[:1].upper() + text[1:], "at": time.time(), "from": source}
            self.facts.append(fact)
            del self.facts[:-400]
            self._save()
            return fact

    def change(self, fid, text):
        text = text.strip(" .\n")[:200]
        if len(text) < 4 or SECRET.search(text):
            return False
        with self.lock:
            same = [f["id"] for f in self.facts if f["id"] != fid and fuzz.ratio(fold(clean(f["text"])), fold(clean(text))) >= 90]
            for f in self.facts:
                if f["id"] == fid:
                    f.update(text=text, at=time.time())
            self.facts = [f for f in self.facts if f["id"] not in same]
            self._save()
        return True

    def remove(self, *ids):
        with self.lock:
            n = len(self.facts)
            self.facts = [f for f in self.facts if f["id"] not in ids]
            self._save()
            return n - len(self.facts)

    def find(self, text):
        """Факти, про які йдеться: для «забудь про каву»."""
        q = stems(text)
        with self.lock:
            hits = [(len(q & stems(f["text"])) / max(1, len(q)), f) for f in self.facts] if q else []
        return [f for s, f in sorted(hits, key=lambda h: -h[0]) if s >= .5]

    def relevant(self, text, limit=40):
        """Небагато фактів даємо всі, з великої пам'яті обираємо доречні й найсвіжіші."""
        with self.lock:
            facts = list(self.facts)
        if len(facts) <= limit:
            return facts
        q = stems(text)
        ranked = sorted(facts, key=lambda f: (-len(q & stems(f["text"])), -f["at"]))
        chosen = {f["id"] for f in ranked[:limit * 2 // 3]} | {f["id"] for f in facts[-limit // 3:]}
        return [f for f in facts if f["id"] in chosen]

    # ----- вивчені формулювання -----
    def learn(self, said, does):
        said = normalize(said)
        if not said or not does:
            return None
        with self.lock:
            self.phrases = [p for p in self.phrases if p["said"] != said]
            item = {"id": uuid.uuid4().hex[:8], "said": said, "does": does, "at": time.time()}
            self.phrases.append(item)
            self._save()
            return item

    def unlearn(self, *ids):
        with self.lock:
            self.phrases = [p for p in self.phrases if p["id"] not in ids]
            self._save()

    def recall_phrase(self, text):
        q = fold(normalize(text))
        with self.lock:
            best = max(self.phrases, key=lambda p: fuzz.ratio(fold(p["said"]), q), default=None)
        return best if best and fuzz.ratio(fold(best["said"]), q) >= 92 else None

    # ----- минулі розмови -----
    def _load_talks(self):
        out = collections.deque(maxlen=4000)
        try:
            with open(self.talks_path, encoding="utf-8") as f:
                for line in f:
                    try:
                        d = json.loads(line)
                        out.append((float(d["at"]), str(d["you"]), str(d["me"])))
                    except (ValueError, KeyError, TypeError):
                        continue
        except OSError:
            pass
        return out

    def log_talk(self, you, me):
        if SECRET.search(you):
            return
        with self.lock:
            item = (time.time(), you[:600], me[:900])
            self.talks.append(item)
            self.talks_path.parent.mkdir(parents=True, exist_ok=True)
            if self.talks_path.exists() and self.talks_path.stat().st_size > 6_000_000:
                self._rewrite_talks()
            else:
                with open(self.talks_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"at": item[0], "you": item[1], "me": item[2]}, ensure_ascii=False) + "\n")

    def unread(self):
        """Розмови, з яких іще не зроблено нотаток: наприклад, програму закрили одразу після них."""
        with self.lock:
            return [t for t in self.talks if t[0] > self.studied][-24:]

    def mark_studied(self, at):
        with self.lock:
            self.studied = max(self.studied, at)
            self._save()

    def forget_talks(self):
        with self.lock:
            self.talks.clear()
            self.studied = time.time()
            self._save()
            self.talks_path.unlink(missing_ok=True)

    def _rewrite_talks(self):
        tmp = self.talks_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for at, you, me in self.talks:
                f.write(json.dumps({"at": at, "you": you, "me": me}, ensure_ascii=False) + "\n")
        tmp.replace(self.talks_path)

    def search_talks(self, text, before, n=3):
        """Уривки минулих розмов, найближчі до теми. Рідкісні слова важать більше."""
        q = stems(text)
        with self.lock:
            talks = [t for t in self.talks if t[0] < before]
        if not q or not talks:
            return []
        docs = [stems(t[1] + " " + t[2]) for t in talks]
        df = collections.Counter(s for d in docs for s in d & q)
        w = {s: math.log(1 + len(docs) / df[s]) for s in df}
        scored = sorted(((sum(w[s] for s in d & q), i) for i, d in enumerate(docs) if d & q), reverse=True)
        need = .45 * sum(w.values())
        return [talks[i] for s, i in scored[:n] if s >= need and (len(docs[i] & q) >= 2 or len(q) <= 2)]

    def forget_everything(self):
        with self.lock:
            self.facts, self.phrases = [], []
            self.forget_talks()
