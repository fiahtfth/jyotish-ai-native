"""Current, explicitly reported circumstances. No chart scores or inferred demographics."""
from dataclasses import dataclass
import re

from . import forecast_reply

# Only full, affirmative statements can change a saved state. A later change
# can also clear one. These rules never learn from a model-generated answer.
_I = r"(?:i am|i'm) (?:(?:currently|now|already) )?"
_STATES = (
    ("employment", "independent", _I + r"(?:self[- ]employed|a freelancer|a sole trader|a business owner|a freelance [a-z]+)(?: (?:and |but )?i? ?work alone)?|"
     r"i (?:work for myself|freelance|(?:run|own|manage) (?:my own|a|my) (?:small )?(?:business|shop|company|practice|firm))(?: for [\w-]+ years)?|"
     r"i(?: have|'ve) been (?:running|managing) my (?:own )?(?:business|shop|company|firm)(?: for [\w-]+ years| since (?:19|20)\d\d)?|"
     r"main (?:apna (?:business|kaam) (?:karta|karti|chalata|chalati)|self[- ]employed|freelancer) h(?:oo|u)n|"
     r"मैं (?:अपना (?:व्यवसाय|कारोबार|काम) (?:करता|करती|चलाता|चलाती)|स्वरोज़गार में|फ्रीलांसर) हूँ"),
    ("employment", "employee", _I + r"(?:an? (?:salaried )?employee|salaried|employed)(?: (?:at|by|in) [\w .&-]+)?|"
     r"i (?:now )?work (?:for (?:a |an )?(?:bank|company|firm|employer)|(?:full[- ]time )?at (?:a |an )?(?:bank|company|firm))|"
     r"i (?:now )?have a salaried (?:job|role)|main naukri kart[ai] h(?:oo|u)n|मैं नौकरी (?:करता|करती) हूँ"),
    ("employment", "unemployed", _I + r"(?:unemployed|between jobs|out of work)|i (?:do not|don't) have a job|मेरी नौकरी नहीं है"),
    ("employment", "retired", _I + r"retired|i (?:have )?just retired|मैं रिटायर हो चुका हूँ"),
    ("employment", "unknown", _I + r"(?:no longer|not) (?:self[- ]employed|a freelancer|retired|unemployed|salaried)"),
    ("search", "offer_received", r"i (?:already )?(?:have |(?:have )?(?:already )?(?:received|got|accepted) )(?:a |my )?(?:written|formal) (?:job )?offer(?: in hand)?|"
     r"i've (?:already )?(?:received|got|accepted) (?:a |my )?(?:written|formal) (?:job )?offer|"
     r"mujhe (?:written )?offer (?:letter )?mil (?:gaya|chuka) hai|मुझे (?:लिखित प्रस्ताव|ऑफर लेटर) मिल (?:गया|चुका) है"),
    ("search", "applying", _I + r"(?:(?:still|actively) )?applying(?: for (?:new |another )?(?:jobs?|roles?))?|"
     r"main (?:abhi )?(?:job ke liye )?apply kar rah[ai] h(?:oo|u)n|मैं (?:अभी )?आवेदन कर रह[ाी] हूँ"),
    ("search", "interviewing", _I + r"interviewing(?: for (?:a |another )?(?:job|role))?|"
     r"(?:i have (?:a final |an )?interview |my (?:final )?interview (?:is )?)(?:scheduled|booked)|"
     r"mera (?:final )?interview (?:tay|scheduled|fix) hai|मेरा (?:अंतिम )?इंटरव्यू (?:तय|फिक्स) है"),
    ("search", "not_searching", r"i (?:am not|stopped) applying(?: for jobs)?|i'm not looking for a job"),
    ("search", "unknown", r"i (?:declined|lost|rejected) (?:the |my |that )?(?:written )?(?:job )?offer|"
     r"i (?:have no|no longer have|don't have) (?:a |the )?(?:written )?(?:job )?offer|"
     r"i (?:have )?(?:joined|started) (?:my |the |a )?(?:new )?(?:job|company)|my interview was cancelled"),
    ("review", "review_scheduled", r"my manager (?:has )?scheduled my (?:performance )?review|my (?:performance )?review (?:is )?(?:scheduled|booked)|"
     r"i have a (?:performance )?review scheduled|mera review tay hai|मेरा रिव्यू तय है"),
    ("review", "no_review_scheduled", r"my (?:performance )?review (?:is not scheduled|was cancelled)|i have no review scheduled"),
    ("relationship", "married", _I + r"married|meri shaadi (?:pehle se )?ho (?:gayi|chuki) hai|"
     r"main (?:already )?married h(?:oo|u)n|मेरी शादी (?:पहले ही )?हो (?:गई|चुकी) है|मैं शादीशुदा हूँ"),
    ("relationship", "not_married", _I + r"(?:not married|unmarried|single|divorced|widowed|no longer married)|"
     r"meri shaadi nahi hui hai|मेरी शादी नहीं हुई है"),
    ("study", "student", _I + r"(?:a (?:school |college |university )?student|studying (?:at|in) (?:school|college|university))|"
     r"main student h(?:oo|u)n|मैं (?:छात्र|छात्रा) हूँ"),
    ("study", "unknown", _I + r"no longer a student|i (?:have )?finished my studies"),
    ("move", "unknown", r"i can (?:now )?(?:relocate|move abroad|travel abroad) (?:now|freely|anytime)"),
)
_RULES = [(slot, value, re.compile(expr)) for slot, value, expr in _STATES]
_MOVE_LIMIT = re.compile(r"i (?:cannot|can't|am unable to) (leave (?:my home |the )?country|move abroad|"
                         r"relocate|travel abroad) (?:before|until|till) (20\d\d)")
_DOMAINS = {"relationship": "relationship", "study": "education", "move": "relocation"}


def fact(clause):
    text = " ".join(clause.lower().replace("’", "'").split()).rstrip(".!। ")
    text = re.sub(r"^(?:actually|correction|but|now)[,:]? ", "", text)
    if match := _MOVE_LIMIT.fullmatch(text):
        scope = "any" if match[1] == "relocate" else "travel" if match[1].startswith(("leave", "travel")) else "abroad"
        return "move", f"{scope}-{match[2]}"
    for slot, value, pattern in _RULES:
        if pattern.fullmatch(text):
            return slot, value
    return None


def entry(clause):
    if match := fact(clause):
        slot, _ = match
        return dict(kind="personal", slot=slot, domain=_DOMAINS.get(slot, "career"), quote=clause)


@dataclass(frozen=True)
class Situation:
    employment: str = ""
    search: str = ""
    review: str = ""
    relationship: str = ""
    study: str = ""
    move: str = ""
    location: str = ""
    business_owner: bool = False

    def limit(self, key, text=""):
        if _OTHER.search(text):
            return None
        scope, _, year = self.move.partition("-")
        if (key == "foreign_settlement" or (key == "foreign_travel" and scope == "travel")
                or (key == "relocation" and scope == "any")) and year.isdigit():
            return int(year)
        return None

    def stage(self, event):
        if event == "promotion":
            return self.review
        if event in {"job_change", "job_offer"}:
            return self.search
        return ""

    def focus(self, domain):
        """Allowlisted, non-identifying keys for local book ranking."""
        if domain == "career":
            return tuple(v for v in (self.employment, self.search, self.review, self.study) if v and v != "unknown")
        if domain == "education" and self.study == "student":
            return ("student",)
        if domain == "relationship" and self.relationship == "married":
            return ("married",)
        return ()

    def note(self):
        current = [f"{k}={v}" for k, v in vars(self).items()
                   if v and v != "unknown" and k not in {"move", "location", "business_owner"}]
        if self.location:
            current.append("current place as stated by the user: " + self.location)
        if year := self.limit("foreign_settlement"):
            action = {"travel": "travel abroad", "any": "relocate", "abroad": "move abroad"}[self.move.split("-")[0]]
            current.append(f"cannot {action} before {year}")
        if not current:
            return ""
        example = {
            "independent": "For independent work consider clients, earnings and responsibilities. Avoid assuming a manager.",
            "employee": "For a salaried role distinguish extra responsibility from a formal change of title or pay.",
            "unemployed": "Distinguish returning to work from advancing within an existing job.",
            "retired": "Do not assume they want to return to paid work.",
        }.get(self.employment, "")
        if self.study == "student":
            example += " For study or early work distinguish course decisions, internships and paid roles."
        return ("Current user reports only (not chart evidence): " + ", ".join(current) +
                ". Only use details relevant to this question. Do not project them back into the past "
                "or treat it as evidence that changes an event date or likelihood. " + example).strip()

    def conflict(self, reply):
        """Narrow positive contradictions to fix before releasing generated text."""
        if self.employment in {"independent", "retired", "unemployed"} and re.search(
                r"\b(?:ask|tell|speak to|talk to|meet|with) your (?:current )?(?:boss|manager|employer)\b|"
                r"\byour (?:current )?(?:employer|boss|manager) (?:will|may|can|should)\b|"
                r"आपके मैनेजर|अपने मैनेजर से|apne manager se", reply, re.I):
            return "Do not assume a current manager or employer."
        if self.relationship == "married" and re.search(
                r"your (?:first wedding|future (?:spouse|wife|husband))|when you (?:get married|marry)|"
                r"आपकी शादी होगी|aapki shaadi hogi", reply, re.I):
            return "They are already married. Address the existing relationship."
        if self.search in {"interviewing", "offer_received"} and re.search(
                r"are you still applying|have you started interviewing|अभी आवेदन कर रहे|abhi apply kar", reply, re.I):
            return "The user has already told you their job search stage."
        if self.search == "offer_received" and re.search(
                r"if you get a verbal yes|do you already have a written offer|लिखित प्रस्ताव मिला है\?|"
                r"kya .*written offer mila", reply, re.I):
            return "They already have a written offer. Do not ask them to obtain it again."
        return ""


def resolve(entries):
    """Re-read only explicit self statements, newest first, including legacy saved quotes."""
    values = {}
    for item in entries:
        if item.get("kind") != "personal" or item.get("slot") == "goal":
            continue
        if item.get("slot") == "location" and re.fullmatch(
                r"(?:(?:actually|correction)[,:]? )?i (?:(?:currently|now) )?(?:live in|am based in) [\w ,.'’-]{2,70}",
                item.get("quote", ""), re.I):
            values.setdefault("location", item["quote"])
        if match := fact(item.get("quote", "")):
            slot, value = match
            if slot == "employment" and slot not in values and value == "independent":
                values["business_owner"] = bool(re.search(
                    r"\b(?:business|shop|firm|practice|company)\b|व्यवसाय|कारोबार", item["quote"], re.I))
            values.setdefault(slot, value)
    return Situation(**values)


# These are clarification choices, never a silent change to a different
# forecast. In particular "more clients" isn't a formal promotion.
_CLARIFY = {
    "independent": (
        "You work for yourself. When you say promotion, do you mean bigger clients, higher earnings or a move into a salaried role?",
        "आप अपना काम करते हैं। तरक्की से आपका मतलब बड़े ग्राहक, ज़्यादा कमाई या किसी कंपनी में नौकरी है?",
        "Aap apna kaam karte hain. Tarakki se aapka matlab bade clients, zyada kamai ya salaried job hai?"),
    "return": (
        "Are you asking about returning to work or moving into a more senior role?",
        "आप काम पर लौटने की बात कर रहे हैं या किसी ऊँचे पद की?",
        "Aap kaam par lautne ki baat kar rahe hain ya kisi senior role ki?"),
    "offer": (
        "You already have a written offer. Are you asking when you might start that job or when another offer might come?",
        "आपको लिखित प्रस्ताव मिल चुका है। आप उस नौकरी में काम शुरू करने का समय पूछ रहे हैं या दूसरे प्रस्ताव का?",
        "Aapko written offer mil chuka hai. Aap us job ki joining ke baare mein pooch rahe hain ya doosre offer ke baare mein?"),
    "married": (
        "You mentioned you’re married. Do you mean your current relationship or a separate ceremony?",
        "आपने बताया था कि आपकी शादी हो चुकी है। आप अपने रिश्ते की बात कर रहे हैं या किसी अलग समारोह की?",
        "Aapne bataya tha ki aapki shaadi ho chuki hai. Aap apne rishte ki baat kar rahe hain ya kisi alag ceremony ki?"),
    "move": (
        "You mentioned you can’t move before {year}. Would you like to look at preparations now or the move itself from {year} onward?",
        "आपने बताया कि {year} से पहले जाना संभव नहीं है। आप अभी की तैयारी के बारे में जानना चाहेंगे या {year} से आगे जाने के समय के बारे में?",
        "Aapne bataya ki {year} se pehle jaana mumkin nahi hai. Abhi ki taiyari dekhein ya {year} se aage move ka waqt?"),
    "business": (
        "You already run a business. Do you mean expanding it or starting another one?",
        "आपका कारोबार चल रहा है। आप उसका विस्तार करना चाहते हैं या नया कारोबार शुरू करना चाहते हैं?",
        "Aapka business chal raha hai. Aap usse badhana chahte hain ya doosra business shuru karna chahte hain?"),
}
_ANOTHER = re.compile(r"\b(?:another|second|different|other|alternative|next|new)\s+(?:written |job )?offer|"
                      r"\b(?:another|second|different|other)\s+job|दूसर[ाे]|doosr[ae]", re.I)
_OTHER = re.compile(r"\b(?:my (?:wife|husband|partner|son|daughter|friend|brother|sister|mother|father)|"
                    r"if i|what if|hypothetically|suppose|imagine|agar|mer[ie] (?:beta|beti|pati|patni|bhai|behen))\b|"
                    r"अगर|मेरे (?:बेटे|पति|भाई)|मेरी (?:बेटी|पत्नी|बहन)", re.I)


def another_offer(text):
    return bool(_ANOTHER.search(text))


def clarify(state, key, text, period):
    if _OTHER.search(text):
        return ""
    choice = ""
    if key == "promotion" and not re.search(r"\b(?:future job|at my job|salaried role|as an employee|my manager)\b", text, re.I):
        if state.employment == "independent":
            choice = "independent"
        elif state.employment in {"retired", "unemployed"}:
            choice = "return"
    elif key in {"job_offer", "first_job"} and state.search == "offer_received" and not another_offer(text):
        choice = "offer"
    elif key in {"marriage", "meet_partner"} and state.relationship == "married" and not re.search(
            r"remarr|another marriage|second marriage|registration|anniversary|ceremony|married life|"
            r"marriage (?:improve|last|work)|दूसरी शादी|दोबारा|dobara|doosri shaadi", text, re.I):
        choice = "married"
    elif key == "business_launch" and state.business_owner and not re.search(
            r"\b(?:new|another|second)\b", text, re.I):
        choice = "business"
    elif period and (year := state.limit(key)):
        if period[1].year < year:
            choice = "move"
    if not choice:
        return ""
    return _CLARIFY[choice][forecast_reply.language_index(text)].format(year=state.limit(key))


def followup_target(key, text):
    """Disambiguate only an explicit answer to the immediately preceding choice."""
    t = text.lower().strip().rstrip("!.?। ")
    if key in {"job_offer", "first_job"}:
        if re.fullmatch(r"(?:the |my )?(?:joining|joining date|start date|first one|पहला|जॉइनिंग)|"
                        r"when (?:can|will|do) i (?:join|start)", t):
            return "When will I join the new company?"
        if re.fullmatch(r"another offer|another job|second one|दूसरा ऑफर|doosra offer", t):
            return "When will I get another job offer?"
    if key in {"promotion", "business_launch"}:
        if t in {"bigger clients", "more clients", "business growth", "expansion", "बड़े ग्राहक", "bade clients"}:
            return "How can I grow my business and attract clients?"
        if t in {"higher earnings", "income", "earnings", "ज़्यादा कमाई", "zyada kamai"}:
            return "What are my income prospects?"
        if t in {"a salaried role", "salaried job", "employment", "returning to work", "नौकरी"}:
            return "When will I find a job?"
        if key == "business_launch" and t in {"another one", "another business", "a new business"}:
            return "When will I start another business?"
    if key in {"marriage", "meet_partner"} and t in {"my relationship", "current relationship", "married life"}:
        return "How is my married life?"
    if key in {"foreign_settlement", "foreign_travel", "relocation"}:
        action = {"foreign_settlement": "move abroad", "foreign_travel": "travel abroad",
                  "relocation": "relocate"}[key]
        if when := re.fullmatch(r"(?:(?:from|in) )?(20\d\d)(?: onwards?)?", t):
            return f"Can I {action} in {when[1]}?"
    return ""
