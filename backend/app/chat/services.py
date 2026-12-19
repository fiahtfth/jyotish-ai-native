"""Conversational access to chart services. No model is used to collect inputs or invent results."""
import json
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta

from .. import geo, reply_language
from ..astro import matching, muhurta, panchang, prashna
from ..astro.engine import BirthInput, engine
from ..db import _utcnow
from . import chart_clues, language, memory, quality, reading_intent


_MATCH = re.compile(r"kund[al]*i.{0,18}(?:match|milan|mila[on])|match(?:ing)?.{0,22}(?:kund|charts?|horoscopes?)|"
                    r"(?:marriage|chart|kundli|partner|our) compatibility|compatibility (?:with|check|matching)|"
                    r"^matching$|^compatibility$|gun[a]? milan|कुंडली मिल|कुण्डली मिल|गुण मिलान")
_MUH = re.compile(r"m[au]h[uo]+r[at]+|मुहूर्त|शुभ दिन|auspicious (?:time|date|day)|shubh (?:din|samay)")
_PAN = re.compile(r"panchang|panchangam|पंचांग|राहु काल|राहुकाल|rahu ?ka+la?m?|abhijit (?:muhur|time)|अभिजीत मुहूर्त|आज की तिथि")
_YEAR = re.compile(r"varsh[ae]? ?phal|year ahead reading|varsha chart|annual (?:chart|reading|horoscope|report|forecast)|"
                   r"yearly (?:chart|reading|horoscope|report|forecast)|solar return|वर्षफल|वार्षिक (?:कुंडली|फल)")
_HORARY = re.compile(r"\b(?:prashna|prashan|horary)\b|प्रश्न कुंडली")
_PDF = re.compile(r"\bpdf\b|पीडीएफ|download (?:my )?(?:kundli|report|chart)")
_CANCEL = re.compile(r"(?:cancel|stop|forget it|never ?mind|skip|leave it|rehne do|chhodo|रहने दो|छोड़ो)[.!?। ]*")
_EVENTS = {
    "vehicle": r"\b(?:car|bike|vehicle|scooter|gaadi|gadi)\b|गाड़ी|वाहन|कार",
    "griha_pravesh": r"grih?a? ?prave|house ?warming|move into|moving into|गृह प्रवेश",
    "vivah": r"marry|marriage|wedding|sha+di|vivah|विवाह|शादी",
    "travel": r"travel|journey|trip|yatra|यात्रा|सफर",
    "business": r"business|venture|shop|vyapar|dukaan|दुकान|व्यापार",
    "property": r"property|land purchase|buy.{0,12}(?:flat|home|house)|मकान|संपत्ति",
    "namkaran": r"nam+a? ?karan|naming|नामकरण",
}
_RELATIONS = {
    "spouse": r"\b(?:husband|wife|partner|spouse|pati|patni)\b|पति|पत्नी",
    "mother": r"\b(?:mother|mom|mum|maa)\b|माँ|माता", "father": r"\b(?:father|dad|papa)\b|पिता",
    "son": r"\b(?:son|beta|bete)\b|बेटे|बेटा", "daughter": r"\b(?:daughter|beti)\b|बेटी",
    "brother": r"\b(?:brother|bhai)\b|भाई", "sister": r"\b(?:sister|behen)\b|बहन",
}
_CITIES = {"दिल्ली": "Delhi, India", "नई दिल्ली": "New Delhi", "मुंबई": "Mumbai", "जयपुर": "Jaipur",
           "लखनऊ": "Lucknow", "पुणे": "Pune", "चेन्नई": "Chennai", "कोलकाता": "Kolkata", "बेंगलुरु": "Bengaluru"}
_MONTHS = "जनवरी फरवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()


def _lang(t, prior):
    if re.search("[\u0900-\u097f]", t):
        return "hi"
    if re.search(r"\b(?:meri|mera|mere|mujhe|ka|ki|ke|mein|mai|aaj|kal|dikhao|batao|chahiye|hai|karna|karwani)\b", t):
        return "hinglish"
    return prior or "en"


def _period(t, today):
    t = t.replace("अगले महीने", "next month").replace("agle mahine", "next month")
    numeric = re.findall(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b", t)
    if numeric:
        days = [date(int(y), int(m), int(d)) for d, m, y in numeric]
        if days[-1] < days[0]:
            raise ValueError("reversed dates")
        return days[0], days[-1]
    for i, month in enumerate(_MONTHS, 1):
        t = t.replace(month, date(2000, i, 1).strftime("%B").lower())
    if re.search(r"day after tomorrow|parso|परसों", t):
        d = today + timedelta(days=2)
    elif re.search(r"\b(tomorrow|kal)\b|कल", t):
        d = today + timedelta(days=1)
    elif re.search(r"\b(today|aaj)\b|आज", t):
        d = today
    else:
        return language.requested_window(t, today)
    return d, d


def _place_candidates(query):
    query = _CITIES.get(query, {"bangalore": "Bengaluru", "bombay": "Mumbai", "calcutta": "Kolkata", "madras": "Chennai"}.get(query, query))
    parts = [part.strip().casefold() for part in query.split(",")]
    hits = geo.search_places(query, limit=20)
    exact = [h for h in hits if h["name"].casefold() == parts[0]]
    choices = [h for h in exact
               if all(part in h["label"].casefold() for part in parts[1:])]
    return choices


def _place(query):
    choices = _place_candidates(query)
    return choices[0] if len(choices) == 1 else None


def _city_in(t):
    # Only resolve a place actually named in the request. A month isn't a place.
    for word in sorted(_CITIES, key=len, reverse=True):
        if word in t:
            return _place(_CITIES[word])
    # Event words such as Wedding are also real place names.
    for match in re.finditer(r"(?=(?:\b(?:in|at|for|from|near|panchang|panchangam|muhurat|muhurta)\s+|^)"
                             r"([a-z][a-z .,'-]{1,48}?)(?=\s+(?:on|for|in|today|tomorrow|next|this|ka|ki|mein|me|from|panchang|muhurat|prashna)\b|[?!]|$|\s+\d))", t):
        name = match[1].strip(" .,")
        if re.search(r"\b(?:today|tomorrow|yesterday|january|february|march|april|may|june|july|august|september|october|november|december|next|this|career|general|job|money|education|panchang|muhurta|prashna)\b", name):
            continue
        if any(re.search(pattern, name) for pattern in _EVENTS.values()):
            continue
        if city := _place(name):
            return city
    return None


def _candidates(profile, t):
    others = [p for p in profile.user.profiles if p.id != profile.id]
    named = [p for p in others if p.display_name and re.search(
        r"(?<!\w)" + re.escape(p.display_name.strip().casefold()) + r"(?!\w)", t)]
    if named:
        return named
    rel = next((r for r, pattern in _RELATIONS.items() if re.search(pattern, t)), None)
    if re.search(r"back to (?:my|self)|my own|मेरी अपनी", t):
        rel = "self"
    return [p for p in others if rel and p.relation == rel]


def _name(p):
    return p.display_name or p.relation or "Self"


# Date and time supplied for a one-off match stay out of stored messages and external prompts.
# Expired or missing drafts (including worker restarts) require fresh input, never a guessed value.
_drafts = {}
_lock = threading.Lock()


def _draft(key, value=None, *, clear=False):
    with _lock:
        now = time.monotonic()
        for k in list(_drafts):
            if _drafts[k][0] <= now:
                del _drafts[k]
        if clear:
            _drafts.pop(key, None)
        elif value is not None:
            if len(_drafts) >= 512:
                del _drafts[next(iter(_drafts))]
            _drafts[key] = (now + 900, value)
        return _drafts.get(key, (None, {}))[1].copy()


def _birth_date(t):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%d %b %Y", "%B %d %Y"):
        try:
            return datetime.strptime(t.replace(",", ""), fmt).date()
        except ValueError:
            continue


def _birth_time(t):
    t = t.replace(".", "").replace(" ", "")
    for fmt in ("%I:%M%p", "%I%p", "%H:%M"):
        try:
            return datetime.strptime(t, fmt).time()
        except ValueError:
            continue


def pending(conv, before=None):
    for m in reversed(conv.messages):
        if m is not before and m.role == "assistant":
            return json.loads(m.meta_json or "{}").get("service_state", {})
    return {}


def match_turn(conv, text):
    return pending(conv).get("service") == "match" or bool(_MATCH.search(text.casefold()))


def free_command(text):
    """Deterministic tool lookups can start without a reading balance."""
    t = text.casefold().strip().rstrip("?.!। ")
    return bool(re.fullmatch(
        r"(?:(?:download|give me|send me) )?(?:my )?(?:(?:kundli|chart|report) )?(?:pdf|पीडीएफ)(?: report)?|"
        r"family profiles?|switch profiles?|switch back to my profile|change profile|add a profile", t))


def clue_reaction(t, clue):
    rejected = re.match(r"^(?:wrong\b|incorrect\b|that.s wrong|you were wrong|but you said|galat\b|गलत)", t)
    if not clue:
        return None, None
    patterns = {
        "partner": r"(?:(?:she|he|my partner|my wife|my husband) (?:is|was) from|it (?:is|was)|she.s from|he.s from)",
        "profession": r"(?:i am (?:a|an)|i work as (?:a|an)|my profession is)",
        "stream": r"(?:i studied|my stream was|my degree was in)",
        "college": r"(?:my college was in|i graduated in|i studied in)",
    }
    correction = None
    if clue in patterns and not memory._SENSITIVE.search(t):
        correction = re.fullmatch(r"(?:(?:no|wrong|actually)[., ]+)?" + patterns[clue] +
                                  r"\s+([a-z\u0900-\u097f][a-z\u0900-\u097f .,\-]{1,64})", t)
    return rejected, correction


def free_clue_reaction(conv, profile, text):
    last = next((m for m in reversed(conv.messages) if m.role == "assistant"), None)
    meta = memory.reading_meta(last) if last else {}
    if meta.get("fingerprint") != profile.calc_fingerprint:
        return False
    return any(clue_reaction(text.casefold().strip().rstrip("?.!। "),
                             meta.get("chart_clue") or meta.get("corrected_clue")))


class Turn:
    def __init__(self, db, conv, profile, msg, text):
        from . import orchestrator
        self.o = orchestrator
        self.db, self.conv, self.p, self.msg = db, conv, profile, msg
        self.t = text.casefold().strip().rstrip("?.!। ")
        self.state = pending(conv, msg)
        if self.state.get("fingerprint") != profile.calc_fingerprint:
            self.state = {}
        self.lang = reply_language.selected.get() or _lang(self.t, self.state.get("lang"))

    @property
    def key(self):
        return (self.p.user_id, self.p.id, self.conv.id, self.p.calc_fingerprint, self.state.get("draft_id"))

    def say(self, en, hi, roman):
        return {"en": en, "hi": hi, "hinglish": roman}[self.lang]

    def reply(self, text, *, kind="text", free=False, **meta):
        self.o._add_msg(self.db, self.conv, "assistant", text, kind=kind,
                        meta={"service": self.state.get("service"), "service_free": free,
                              "fingerprint": self.p.calc_fingerprint, **meta})
        return True

    def ask(self, step, question, **meta):
        self.state.update(step=step, lang=self.lang, fingerprint=self.p.calc_fingerprint)
        return self.reply(question, free=True, service_state=self.state, **meta)

    def review_turn(self):
        t = self.t
        last = next((m for m in reversed(self.conv.messages) if m.role == "assistant"), None)
        meta = memory.reading_meta(last) if last else {}
        if meta.get("fingerprint") != self.p.calc_fingerprint:
            meta = {}
        clue = meta.get("chart_clue") or meta.get("corrected_clue")
        if clue:
            rejected, correction = clue_reaction(t, clue)
            if rejected or correction:
                source = meta.get("original_reading") or last.id
                entries = []
                if correction:
                    entries.append({"kind": "family" if clue == "partner" else "personal",
                                    "domain": meta.get("reading_domain"), "slot": clue + "_origin",
                                    "quote": self.msg.content[:110], "correction": True,
                                    "fingerprint": self.p.calc_fingerprint})
                miss = bool(rejected or (correction and correction[1].strip(" .") not in last.content.casefold()))
                if miss:
                    item = memory.reading_feedback("disagreed", last, meta.get("reading_domain"), clue)
                    entries.append(dict(item, reading_id=source))
                self.msg.meta_json = json.dumps({memory.KEY: entries}, ensure_ascii=False)
                answer = self.say("I got that guess wrong. I won’t count it as a match.",
                                  "मेरा अनुमान गलत था। इसे सही नहीं गिना जाएगा।",
                                  "Mera andaza galat tha. Ise match nahi ginunga.") if miss else ""
                if rejected and clue == "partner" and re.search(r"\b(?:three|3)\b", t):
                    answer += " " + chart_clues.reading("partner", "three states", self.o.chart_facts(self.p),
                                                        self.p, self.say, self.lang == "hi")
                if correction:
                    answer += " " + self.say("I’ll treat that as information you provided.",
                                             "यह जानकारी आपने दी है।", "Ye jaankari aapne di hai.")
                return self.reply(answer.strip(), free=True, original_reading=source,
                                  corrected_clue=clue, reading_domain=meta.get("reading_domain"))
        if re.fullmatch(r"(?:what is|what.s|tell me) (?:the )?state of my (?:life ?partner|spouse|wife|husband)", t):
            return self.reply(self.say("Do you mean where your partner is from or how they’re doing?",
                                       "आप मूल स्थान पूछ रहे हैं या हालचाल?",
                                       "Aap partner ka hometown pooch rahe hain ya haalchaal?"),
                              free=True, clarify_partner=True)
        if meta.get("clarify_partner") and re.fullmatch(r"(?:the )?(?:state|origin|hometown|location|where .*from|indian state)", t):
            self.t = "which state is my life partner from"
        if quality.CHECK.search(t) and not chart_clues.STUDY.search(t):
            if self.p.birth_time_precision == "unknown" or self.o.is_minor(self.p) or self.o._is_other(self.p):
                return self.reply(self.say("This check needs your own adult chart and a recorded birth time.",
                                           "इस जाँच के लिए अपनी वयस्क कुंडली और जन्म समय चाहिए।",
                                           "Is check ke liye apni adult kundli aur birth time chahiye."), free=True)
            prior = next((m for m in reversed(self.conv.messages) if m.role == "assistant"
                          and memory.reading_meta(m).get("fingerprint") == self.p.calc_fingerprint
                          and memory.reading_meta(m).get("past_checks")), None)
            if prior:
                return self.reply(prior.content, free=True, repeated_check=prior.id)
            rows = quality.historical_checks(
                self.o.chart_facts(self.p), self.p, self.o._today_at(self.o.birth_input(self.p)),
                reported=memory.saved(self.conv.messages, self.p.calc_fingerprint))
            return self.reply(quality.check_reply(rows), past_checks=rows, free=not rows)
        return False

    def run(self):
        t = self.t
        old = self.state.get("service")
        if not old and self.review_turn():
            return True
        t = self.t
        if old and _CANCEL.fullmatch(t):
            _draft(self.key, clear=True)
            return self.reply(self.say("Of course. We can leave that here.", "ठीक है, इसे यहीं छोड़ते हैं।",
                                       "Theek hai, ise yahin chhod dete hain."), free=True)
        service = next((key for key, pat in (("pdf", _PDF), ("match", _MATCH), ("annual", _YEAR),
                       ("prashna", _HORARY), ("panchang", _PAN), ("muhurta", _MUH)) if pat.search(t)), None)
        chart = self.o.detect_varga(t)
        show = language.show_chart(t, chart) or bool(re.search(
            r"(kund[al]*i|chart|navamsh?a|d-?\d+|कुंडली|कुण्डली|नवांश).{0,15}(dikha|दिखा)|"
            r"^(?:my |meri )?(?:kundali|navamsh?a|dashamsha|जन्म कुंडली|कुंडली|नवांश)$", t))
        relative = next((r for r, pattern in _RELATIONS.items() if re.search(pattern, t)), None)
        other = relative and relative != self.p.relation
        family_command = re.search(r"\b(?:switch profiles?|change profile|family profiles?|family members?|"
                                   r"add (?:a |my )?(?:new |family )?(?:profile|member))\b|प्रोफ़ाइल बदल", t)
        family_context = re.search(r"chart|kund[al]*i|profile|reading|consultation|कुंडली|switch (?:back )?to|"
                                   r"ask about|consult (?:for|about)|^add |career|studies|education|padhai|पढ़ाई|करियर", t)
        explicit_profile = family_command or re.search(
            r"\b(?:profile|switch (?:back )?to|add my|consult for)\b|प्रोफ़ाइल", t)
        if not (service or old or explicit_profile) and reading_intent.resolve(self.conv, self.p, t):
            # A question about a family member can be a reading of the active
            # chart. Let the normal privacy, context and message pipeline run.
            return False
        # The chart owner and the person mentioned in a question can differ.
        clue = chart_clues.request(t) if not service and not old else None
        own_chart = ((chart_clues.OWN.search(t) and (
                         relative in (None, "spouse") or language.asks_for_interpretation(t)
                         or re.search(r"my (?:relationship|bond|connection) with", t)))
                     or chart_clues.FUTURE_PARTNER.search(t)
                     or (clue == "partner" and not re.search(r"(?:wife|husband|spouse|partner)[’']?s (?:birth )?(?:kundali|kundli|chart)", t)))
        if service in ("annual", "pdf") or (not service and (family_context or family_command)
                                             and (explicit_profile or not own_chart)):
            family = _candidates(self.p, t)
            if family or other or (family_command and not service):
                return self.family(family)
        if not service and not old and not explicit_profile:
            topic = clue
            retry = False
            if not topic and chart_clues.RETRY.fullmatch(t):
                last = next((m for m in reversed(self.conv.messages) if m.role == "assistant"), None)
                previous = json.loads(last.meta_json or "{}") if last else {}
                if previous.get("fingerprint") == self.p.calc_fingerprint:
                    topic = previous.get("chart_clue")
                retry = bool(topic)
                if retry and previous.get("asked_state") and not re.fullmatch(r"which (?:city|town|place)", t):
                    t += " state"
            if topic and not (topic == "partner" and self.o.is_minor(self.p)) and not self.o._is_other(self.p):
                if self.p.birth_time_precision == "unknown":
                    return self.reply(self.say(
                        "With no birth time, I can’t check the house rulers for that guess. If you find a time, you can add it in your birth details.",
                        "जन्म समय के बिना इन भावों की पुष्टि नहीं हो सकती। समय मिले तो जन्म विवरण में जोड़ सकते हैं।",
                        "Birth time ke bina ye houses verify nahi honge. Time mile toh birth details mein add kar sakte hain."), free=True)
                known = next((e for e in memory.saved(self.conv.messages, self.p.calc_fingerprint)
                              if e.get("slot") == topic + "_origin" and e.get("fingerprint") == self.p.calc_fingerprint), None)
                if known:
                    if topic != "partner":
                        return self.reply(self.say("You told me this earlier.", "यह जानकारी आपने दी थी।",
                                                   "Ye aapne pehle bataya tha.") + " “" + known["quote"] + "”", free=True)
                    else:
                        return self.reply(self.say("You already told me this. I can’t independently infer the location.",
                                                    "यह आपने बताया था। कुंडली से जगह की पुष्टि नहीं होती।",
                                                    "Aapne ye bataya tha. Kundli se jagah confirm nahi hoti.")
                                          + " “" + known["quote"] + "”", free=True)
                facts = self.o.chart_facts(self.p)
                text = chart_clues.reading(topic, t, facts, self.p, self.say, self.lang == "hi", retry=retry)
                return self.reply(text, chart_clue=topic, asked_state=bool(chart_clues.STATE.search(t)),
                                  reading_domain={"partner": "relationship", "profession": "career"}.get(topic, "education"),
                                  free=retry)
        if not service and show:
            if "नवांश" in t:
                chart = "D9"
            self.o._show_chart(self.db, self.conv, self.p, self.o.reading_facts(self.p), chart or "D1", lang=self.lang)
            return True
        if not service and not old:
            if re.fullmatch(r"what can you do|help|how can you help(?: me)?|क्या पूछ सकते हैं|kya pooch sakta hu", t):
                return self.reply(self.say(
                    "You can ask about something happening in your life, or ask to see a chart or download a PDF. I can also compare two kundlis, look for a muhurta, check the Panchang, cast a Prashna chart or read your year ahead. To talk about someone else, try “switch to my daughter’s profile”.",
                    "आप अपनी किसी उलझन पर बात कर सकते हैं, कुंडली देख सकते हैं या PDF माँग सकते हैं। मिलान, मुहूर्त, पंचांग, प्रश्न कुंडली और वर्षफल भी यहीं पूछ सकते हैं। किसी और के लिए उनकी प्रोफ़ाइल खोलने को कहें।",
                    "Aap apni situation ke baare mein baat kar sakte hain, kundli dekh sakte hain ya PDF maang sakte hain. Milan, muhurat, Panchang, Prashna aur Varshaphal bhi yahin pooch sakte hain."), free=True)
            return self.explain_last()
        if service and service != old:
            _draft(self.key, clear=True)
            self.state = {"service": service}
            if service == "match":
                self.state["draft_id"] = uuid.uuid4().hex
        if not service and self.state.get("step") != "topic" and (re.search(r"^(?:what |how |when |why |tell me |will |should |explain |show me )", t)
                            or self.o.REPORT_PAT.search(t)):
            _draft(self.key, clear=True)
            return False
        service = service or old
        if service == "pdf":
            if self.p.birth_time_precision == "unknown":
                return self.reply(self.say("With no birth time, this PDF covers the Moon placements possible on your birth date.",
                                           "जन्म समय के बिना इस PDF में उस दिन की संभावित चंद्र स्थितियाँ हैं।",
                                           "Birth time ke bina PDF mein us din ki possible Moon placements hain."),
                                  free=True, pdf_profile_id=self.p.id)
            return self.reply(self.say("You can download the birth chart and report below.",
                                       "आप अपनी जन्म कुंडली और रिपोर्ट यहाँ से डाउनलोड कर सकते हैं।",
                                       "Aap yahan se kundli aur report download kar sakte hain."),
                              free=True, pdf_profile_id=self.p.id)
        try:
            if service == "match":
                return self.match()
            if service == "annual":
                return self.annual()
            return self.calendar(service)
        except (ValueError, ArithmeticError):
            _draft(self.key, clear=True)
            return self.reply(self.say("I couldn’t verify that calculation. Could you check the details?",
                                       "गणना की पुष्टि नहीं हो पाई। क्या आप विवरण जाँच सकते हैं?",
                                       "Calculation verify nahi hui. Details ek baar check karenge?"), free=True)

    def explain_last(self):
        if not re.fullmatch(r"why|why this time|details|breakdown|explain(?: that| the score)?|kyu[n]?|क्यों|विस्तार से", self.t):
            return False
        last = next((m for m in reversed(self.conv.messages) if m.role == "assistant"), None)
        meta = json.loads(last.meta_json or "{}") if last else {}
        if meta.get("fingerprint") != self.p.calc_fingerprint:
            return False
        if (card := meta.get("card")) and card.get("sensitivity"):
            from .forecast_reply import explain
            carry = {k: meta[k] for k in ("domain", "reading_domain", "decision", "requested_window",
                                           "period_requested") if k in meta}
            return self.reply(explain(card, self.say), free=True, **carry)
        if match := meta.get("matching"):
            scores = ", ".join(f"{part} {score:g}/{maximum:g}" for part, (score, maximum) in match["points"].items())
            return self.reply(self.say("The score adds up eight traditional comparisons.",
                                       "आठ पारंपरिक कूटों के अंक जोड़कर यह गुण मिलान बनता है।",
                                       "Ye score aath kooton ke points jodkar aata hai.") + " " + scores + ".", free=True)
        if timing := meta.get("muhurta"):
            first = timing["slots"][0]
            k, n = first["k"], first["n"]
            nak, tithi = first["nakshatra"], first["tithi"]
            return self.reply(self.say(
                f"The first window meets {k} of {n} traditional criteria. It falls under {nak} nakshatra on {tithi} tithi.",
                f"पहले समय में {n} में से {k} मानदंड पूरे हुए। उस समय {nak} नक्षत्र और {tithi} तिथि है।",
                f"Pehle time mein {n} mein se {k} factors match hue. Us waqt {nak} nakshatra aur {tithi} tithi hai."), free=True)
        return False

    def family(self, candidates):
        if not candidates and not self.t.startswith("add ") and re.search(r"family (?:profiles?|members?)|switch profile|change profile", self.t):
            candidates = [p for p in self.p.user.profiles if p.id != self.p.id]
        if candidates:
            text = self.say("Which saved chart should we open?", "किसकी कुंडली खोलें?", "Kiski kundli kholen?")
            if len(candidates) == 1:
                name = _name(candidates[0])
                text = self.say(f"Shall we continue in {name}’s own conversation?",
                                f"क्या हम {name} की बातचीत में आगे बढ़ें?", f"{name} ki chat mein baat karein?")
            return self.reply(text, free=True, profile_choices=[p.id for p in candidates])
        return self.reply(self.say("I’ll need their own birth details. You can add a profile here with permission.",
                                   "उनकी कुंडली के लिए उनकी अनुमति से जन्म विवरण जोड़ें।",
                                   "Unki permission se unki birth details yahan jod sakte hain."),
                          free=True, add_profile=True)

    def annual(self):
        from ..api_extra import varsha_view
        birth = self.o.birth_input(self.p)
        if birth.birth_time_precision == "unknown":
            return self.reply(self.say("An annual chart needs a birth time. We can still discuss the Moon chart.",
                                       "वर्षफल के लिए जन्म समय ज़रूरी है। हम चंद्र कुंडली देख सकते हैं।",
                                       "Varshaphal ke liye birth time chahiye. Hum Moon chart dekh sakte hain."), free=True)
        year = self.o._today_at(birth).year
        m = re.search(r"\b(\d{4})\b", self.t)
        year = int(m[1]) if m else year + int(bool(re.search(r"next year|agle saal|अगले साल", self.t)))
        if (self.state.get("step") == "year" and not m) or not birth.year <= year <= birth.year + 119:
            return self.ask("year", self.say("Which year from birth up to age 119 should I check?",
                                             "जन्म से 119 वर्ष की आयु तक कौन सा साल देखूँ?", "Kaunsa saal dekhna hai?"))
        result = varsha_view(birth, self.o.chart_facts(self.p), year)
        day, lagna = result["return_local"][:10], result["varsha_lagna"]["sign_name"]
        house = result["muntha"]["house_from_varsha_lagna"]
        theme = ("personal goals", "saving and spending", "communication", "home and family", "creativity",
                 "daily routines", "partnerships", "shared responsibilities", "learning", "career",
                 "friends and networks", "rest and reflection")[house - 1]
        hindi = ("अपने लक्ष्य", "बचत और खर्च", "बातचीत", "घर और परिवार", "रचनात्मकता", "दिनचर्या",
                 "साझेदारी", "साझी ज़िम्मेदारियाँ", "पढ़ाई", "कामकाज", "मित्रता", "आराम और चिंतन")[house - 1]
        text = self.say(f"The {year} solar return falls on {day}, with {lagna} rising. "
                        f"Traditionally, Muntha in house {house} draws attention to {theme} for this birthday year.",
                        f"{day} से शुरू होने वाले वर्ष का लग्न {lagna} है। पारंपरिक रूप से मुंथा भाव {house} में होने से {hindi} पर ध्यान देना उपयोगी हो सकता है।",
                        f"{day} se shuru hone wale saal ka lagna {lagna} hai. Muntha house {house} mein hai, isliye {theme} par dhyan dena useful ho sakta hai.")
        if birth.birth_time_precision == "approximate":
            text += self.say(" The birth time makes this provisional.", " जन्म समय अनुमानित है।", " Birth time approximate hai.")
        return self.reply(text, kind="chart", chart=result["chart"], varga="Varsha", annual_year=year)

    def match(self):
        t, s = self.t, self.state
        step = s.get("step")
        # Never save a partner's date, birth time or location in the owner's chat.
        self.msg.kind = "private"
        self.msg.meta_json = json.dumps({"service": "match"})
        self.msg.content = self.say("Kundli matching", "कुंडली मिलान", "Kundli milan") if not step else self.say(
            "Matching details shared privately", "मिलान का विवरण निजी रखा गया", "Matching details private hain")
        if step in ("date", "time", "birthplace"):
            self.msg.content = {
                "date": self.say("Birth date hidden", "जन्म तारीख निजी है", "Birth date private hai"),
                "time": self.say("Birth time hidden", "जन्म समय निजी है", "Birth time private hai"),
                "birthplace": self.say("Birthplace hidden", "जन्म स्थान निजी है", "Birthplace private hai"),
            }[step]
        if self.o.is_minor(self.p) or self.p.birth_time_precision == "unknown":
            return self.reply(self.say("For this comparison I need two adult charts with recorded birth times.",
                                       "मिलान के लिए दोनों वयस्कों के जन्म समय चाहिए।",
                                       "Milan ke liye dono adults ka birth time chahiye."), free=True)
        if t in ("no", "nope", "nahi", "nahin", "नहीं"):
            _draft(self.key, clear=True)
            return self.reply(self.say("Okay, I’ll leave the match here.", "ठीक है, मिलान यहीं रोकते हैं।",
                                       "Theek hai, milan yahin rok dete hain."), free=True)
        saved = _candidates(self.p, t) if step in (None, "partner", "consent") else []
        if len(saved) == 1:
            s["partner"] = saved[0].id
        elif len(saved) > 1:
            return self.ask("partner", self.say("Which saved name should I use?", "किस नाम की कुंडली देखूँ?",
                                                "Kiski kundli dekhun?"))
        partner = next((p for p in self.p.user.profiles if p.id == s.get("partner") and p.id != self.p.id), None)
        if s.get("partner"):
            if not partner or (partner.relation != "self" and not partner.permission_confirmed_at):
                return self.reply(self.say("Please confirm permission in Family profiles first.",
                                           "पहले परिवार की प्रोफ़ाइल में अनुमति की पुष्टि करें।",
                                           "Pehle family profiles mein permission confirm kijiye."), free=True)
            if self.o.is_minor(partner) or partner.birth_time_precision == "unknown":
                return self.reply(self.say("I need an adult partner’s chart with a recorded birth time.",
                                           "साथी की वयस्क उम्र और जन्म समय ज़रूरी हैं।",
                                           "Partner adult hone chahiye aur unka birth time chahiye."), free=True)
        else:
            if step == "consent" and re.fullmatch(r"yes(?:,? i (?:have permission|do|agree))?|haan?(?: ji)?|हाँ|हां|ji|i have permission", t):
                s["consent"] = True
            if not s.get("consent"):
                return self.ask("consent", self.say(
                    "Do you have permission to use the other person’s birth details for this match? You can also give me their saved profile name.",
                    "क्या आपको मिलान के लिए उनके जन्म विवरण इस्तेमाल करने की अनुमति है? आप उनका सहेजा हुआ नाम भी बता सकते हैं।",
                    "Kya aapko milan ke liye unki birth details use karne ki permission hai? Saved profile ka naam bhi bata sakte hain."))
        if not s.get("role"):
            if re.search(r"\b(bride|dulhan|ladki)\b|दुल्हन|लड़की", t):
                s["role"] = "bride"
            elif re.search(r"\b(groom|dulha|ladka)\b|दूल्हा|लड़का", t):
                s["role"] = "groom"
            elif self.p.gender in ("male", "female"):
                s["role"] = "bride" if self.p.gender == "female" else "groom"
            else:
                name = _name(self.p)
                return self.ask("role", self.say(f"For the traditional calculation, is {name} the bride or groom?",
                                                 f"मिलान में {name} दुल्हन हैं या दूल्हा?",
                                                 f"Milan mein {name} bride hain ya groom?"))
        if partner:
            other = self.o.chart_facts(partner)
        else:
            draft = _draft(self.key)
            if step == "date":
                dob = _birth_date(t)
                if dob and (dob.year + 18, dob.month, dob.day) > _utcnow().date().timetuple()[:3]:
                    _draft(self.key, clear=True)
                    return self.reply(self.say("I only compare charts for two adults.", "मिलान केवल दो वयस्कों के लिए है।",
                                               "Milan sirf do adults ke liye hai."), free=True)
                if dob and dob.year >= 1900:
                    draft = {"date": dob}
                    _draft(self.key, draft)
            if not draft.get("date"):
                return self.ask("date", self.say("What’s the adult partner’s birth date? For example, 15 August 1993.",
                                                 "उनकी जन्म तारीख क्या है? जैसे 15/08/1993। दोनों का वयस्क होना ज़रूरी है।",
                                                 "Adult partner ki birth date kya hai? Jaise 15 August 1993."))
            if step == "time" and re.search("unknown|don.t know|pata nahi|नहीं पता", t):
                _draft(self.key, clear=True)
                return self.reply(self.say("Let’s pause here. Without a birth time I can’t verify this match.",
                                           "अभी मिलान रोकते हैं। जन्म समय के बिना पुष्टि नहीं हो सकती।",
                                           "Abhi yahin rokte hain. Birth time ke bina milan verify nahi hoga."), free=True)
            if step == "time":
                clock = _birth_time(t)
                if clock is not None:
                    draft["time"] = clock
                    _draft(self.key, draft)
            if "time" not in draft:
                return self.ask("time", self.say("What time were they born? Please include AM or PM, or use 24-hour time.",
                                                 "उनका जन्म कितने बजे हुआ था? जैसे 8:30 AM या 20:30।",
                                                 "Unka birth time kya tha? Jaise 8:30 AM ya 20:30."))
            city = _place(t) if step == "birthplace" else None
            if not city:
                return self.ask("birthplace", self.say("Which city were they born in? Include the state or country if needed.",
                                                       "उनका जन्म किस शहर में हुआ था? ज़रूरत हो तो राज्य भी बताइए।",
                                                       "Unka janm kis shehar mein hua tha? Zarurat ho toh state bhi batayein."))
            when = datetime.combine(draft["date"], draft["time"])
            try:
                offset = geo.resolve_offset(city["latitude"], city["longitude"], when,
                                            country=city["country"], state=city["state"])
            except (geo.AmbiguousTime, geo.NonexistentTime):
                _draft(self.key, clear=True)
                return self.reply(self.say("The clock changed around that time. Add a profile to verify the local birth time first.",
                                           "उस दिन घड़ी बदली थी। पहले प्रोफ़ाइल में जन्म समय की पुष्टि करें।",
                                           "Us din clock change hui thi. Pehle profile mein birth time confirm kijiye."),
                                  free=True, add_profile=True)
            other = engine.compute(BirthInput("Partner", when.year, when.month, when.day, when.hour, when.minute,
                                              0, city["latitude"], city["longitude"], offset["offset_hours"],
                                              city["name"], settings=self.o.birth_input(self.p).settings))
            _draft(self.key, clear=True)
        own = self.o.chart_facts(self.p)
        result = matching.match(own, other) if s["role"] == "groom" else matching.match(other, own)
        score = f"{result['total']:g}/{result['max']:g}"
        points = {k["name"]: [k["score"], k["max"]] for k in result["kootas"]}
        return self.reply(self.say(
            f"The traditional Ashtakoota score is {score}. It’s one way of comparing the charts, and it can’t decide whether a marriage will work. I’d also talk through how you both handle disagreements and family expectations.",
            f"अष्टकूट मिलान में {score} गुण मिले हैं। सिर्फ़ इस अंक से शादी का भविष्य तय नहीं होता। परिवार की अपेक्षाओं और मतभेदों पर आप दोनों खुलकर बात करें।",
            f"Ashtakoota milan mein {score} gun mile hain. Sirf is score se shaadi ka future tay nahi hota. Family expectations aur disagreements par aapas mein baat karna bhi zaroori hai."),
            matching={"total": result["total"], "max": result["max"], "points": points})

    def calendar(self, service):
        t, s = self.t, self.state
        place = _place(t) if s.get("step") == "city" else _city_in(t)
        if place:
            s["place"] = place
        if service == "prashna":
            domain = self.o.detect_domain(t)
            if re.search(r"medical|surgery|health|illness|court|legal|pregnan|fertility|conceiv|sehat|इलाज|सेहत|मुकदमा", t) or domain in ("litigation", "health", "children"):
                return self.reply(self.say("I can’t use Prashna to predict medical or legal outcomes.",
                                           "प्रश्न कुंडली से इलाज या मुकदमे का नतीजा नहीं बता सकता।",
                                           "Prashna se medical ya legal outcome predict nahi kar sakta."), free=True)
            if self.o.is_minor(self.p) and domain in ("marriage", "relationship"):
                return self.reply(self.say("I can’t read marriage prospects for a minor.",
                                           "नाबालिग की शादी का आकलन नहीं कर सकता।",
                                           "Minor ke liye shaadi ka prediction nahi kar sakta."), free=True)
            if "topic" not in s:
                topic = {"relationship": "marriage", "finance": "money", "relocation": "travel",
                         "debt": "money"}.get(domain, domain)
                if "general" in t or "सामान्य" in t:
                    topic = "general"
                if topic not in prashna.QUESTIONS:
                    return self.ask("topic", self.say("What question would you like to explore through Prashna?",
                                                     "प्रश्न कुंडली से आप किस बारे में पूछना चाहते हैं?",
                                                     "Prashna mein aap kis baare mein poochna chahte hain?"))
                s["topic"] = topic
        if service == "muhurta":
            if re.search(r"surgery|operation|medical|इलाज|ऑपरेशन", t):
                return self.reply(self.say("Please decide treatment timing with your doctor.",
                                           "इलाज का समय डॉक्टर से तय करें।", "Treatment ka time doctor se tay kijiye."), free=True)
            for event, pattern in _EVENTS.items():
                if re.search(pattern, t):
                    s["event"] = event
                    break
            if self.o.is_minor(self.p) and s.get("event") == "vivah":
                return self.reply("I can’t select wedding dates for a minor.", free=True)
            if direction := re.search(r"\b(east|west|north|south)\b", t):
                s["direction"] = direction[1]
        if s.get("place"):
            city = s["place"]
            lat, lon, name = city["latitude"], city["longitude"], city["name"]
        else:
            home = self.o.residence_birth(self.p)
            lat, lon, name = home.lat, home.lon, home.place_label
        now = _utcnow()
        local = now + timedelta(hours=muhurta.place_for(lat, lon, name, now.date()).timezone)
        today = local.date()
        if service != "prashna":
            try:
                period = _period(t, today)
                if not period and place and s.get("relative"):
                    period = _period(s.pop("relative"), today)
                elif period and not s.get("place") and (relative := re.search(
                        r"day after tomorrow|tomorrow|today|parso|परसों|आज|कल|\b(?:aaj|kal)\b|next month", t)):
                    s["relative"] = relative[0]
            except (ValueError, OverflowError):
                return self.ask("date", self.say("Could you check the date? Use YYYY-MM-DD.",
                                                 "तारीख जाँचकर YYYY-MM-DD में बताइए।", "Date YYYY-MM-DD mein batayein."))
            if not period and re.search(r"\d|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday", t):
                return self.ask("date", self.say("Which date do you mean? Please use YYYY-MM-DD.",
                                                 "कृपया तारीख YYYY-MM-DD में बताइए।", "Date YYYY-MM-DD mein batayein."))
            if period:
                s["period"] = [d.isoformat() for d in period]
            if s.get("period"):
                start, end = map(date.fromisoformat, s["period"])
            else:
                start = end = today
        if service == "muhurta" and "event" not in s:
            return self.ask("event", self.say("Which occasion is the muhurta for?",
                                              "किस काम का मुहूर्त देखना है?", "Kis kaam ke liye muhurat chahiye?"))
        if service == "panchang" and not place:
            # Ask again for an unrecognised or ambiguous place, even in "City ka Panchang".
            prefix = re.split(_PAN, t, maxsplit=1)[0]
            possible_city = re.sub(r"\b(?:what|s|is|the|show|me|my|please|give|today|tomorrow|aaj|kal|ka|ki|ke|on|for)\b|[’'?,]", "", prefix).strip()
            if (re.search(r"\b(?:in|at)\s+[a-z]|में", t)
                    or re.search(r"for (?!today|tomorrow|next|this)[a-z]", t) and not period
                    or re.fullmatch("[a-z ]+", possible_city) and _place_candidates(possible_city)):
                s["need_city"] = True
        if not s.get("place") and (service != "panchang" or s.get("need_city")):
            return self.ask("city", self.say("Which city should I use? Include the state or country if the name is shared.",
                                             "कौन सा शहर लें? एक जैसे नाम हों तो राज्य या देश भी बताइए।",
                                             "Kaunsa shehar loon? Same naam ho toh state ya country bhi batayein."))
        birth = self.o.birth_input(self.p)
        if service == "prashna":
            b = prashna.moment_input(lat, lon, name, local, settings=birth.settings)
            result = prashna.analyse(b, s["topic"])
            lagna, lean = result["lagna"]["sign"], result["summary"]["leaning"]
            tone = {"mixed": ("mixed", "मिले-जुले", "mixed"), "favourable": ("supportive", "अनुकूल", "favourable"),
                    "unfavourable": ("less supportive", "कम अनुकूल", "kam favourable")}[lean]
            sign = self.say(*tone)
            return self.reply(self.say(f"The Prashna chart for {name} at {local:%H:%M} has {lagna} rising. "
                                       f"The traditional indications are {sign}, so I wouldn’t take this as a definite yes or no.",
                                       f"{name} में {local:%H:%M} की प्रश्न कुंडली का लग्न {lagna} है। संकेत {sign} हैं, इन्हें पक्का जवाब न मानें।",
                                       f"{name} mein {local:%H:%M} ki Prashna kundli ka lagna {lagna} hai. Signs {sign} hain, ye pakka jawab nahi hai."),
                              prashna={"topic": s["topic"], "cast": result["cast"], "leaning": lean})
        if service == "panchang":
            if start != end or (s.get("step") == "date" and not period):
                return self.ask("date", self.say("Which single date should I check?", "किस तारीख का पंचांग चाहिए?", "Kis date ka Panchang chahiye?"))
            pan = panchang.daily_panchang(start, muhurta.place_for(lat, lon, name, start), settings=birth.settings)
            w = pan["windows"]
            rahu, abhijit = ("–".join(x[:5] for x in w[k]) for k in ("rahu_kaalam", "abhijit"))
            tithi, nak = pan["tithi"]["name"], pan["nakshatra"]["name"]
            rise, sunset = pan["sunrise"]["time"], pan["sunset"]["time"]
            return self.reply(self.say(
                f"In {name} on {start}, the sunrise tithi is {tithi} and the nakshatra is {nak}. Sunrise is {rise} and sunset is {sunset}. Rahu Kaalam is {rahu} and Abhijit is {abhijit}, local time.",
                f"{name} में {start} को सूर्योदय पर तिथि {tithi} और नक्षत्र {nak} है। सूर्योदय {rise}, सूर्यास्त {sunset}। स्थानीय समय के अनुसार राहुकाल {rahu} और अभिजीत {abhijit} है।",
                f"{name} mein {start} ko sunrise par {tithi} tithi aur {nak} nakshatra hai. Sunrise {rise} aur sunset {sunset} hai. Local time mein Rahu Kaalam {rahu} aur Abhijit {abhijit} hai."),
                kind="panchang", panchang=pan, place=name)
        start = max(start, today)
        if not s.get("period") or end < start or (end-start).days >= muhurta.MAX_DAYS:
            s.pop("period", None)
            return self.ask("date", self.say("Which upcoming month or date range should I check? I can scan up to 45 days.",
                                             "कौन सा महीना या तारीख देखें? एक बार में 45 दिन तक देख सकता हूँ।",
                                             "Kaunsa month ya date range dekhun? Ek baar mein 45 din tak dekh sakta hoon."))
        result = muhurta.scan(s["event"], start, end, lat, lon, name,
                              native_facts=self.o.chart_facts(self.p) if birth.birth_time_precision != "unknown" else None,
                              settings=birth.settings, direction=s.get("direction"))
        slots = [slot for slot in result["slots"] if (slot["date"], slot["start"]) > (today.isoformat(), local.strftime("%H:%M"))][:3]
        if not slots:
            s.pop("period", None)
            return self.ask("date", self.say(f"I couldn’t find a suitable upcoming window in {name}. Which other dates should I check?",
                                             f"{name} में उचित समय नहीं मिला। और कौन सी तारीखें देखूँ?",
                                             f"{name} mein suitable time nahi mila. Aur kaunsi dates dekhun?"))
        options = "\n".join(f"{x['date']} · {x['start']}–{x['end']}" for x in slots)
        intro = self.say(f"For {name}, these traditional windows look promising in local time.",
                         f"{name} में स्थानीय समय के अनुसार ये मुहूर्त अनुकूल लगते हैं।",
                         f"{name} ke local time ke hisaab se ye muhurat favourable lagte hain.")
        return self.reply(intro + "\n" + options, kind="timing",
                          muhurta={"event": s["event"], "place": name, "slots": slots})
