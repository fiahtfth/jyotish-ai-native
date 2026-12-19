"""Short, grounded alternatives when a writer is unavailable or goes off topic.

These are interpretive examples, never assertions about someone's biography.
"""
from ..astro.reading_evidence import RELATIONS
from . import chart_clues


_PEOPLE = {
    "mother": ("mother", "माँ", "maa"), "father": ("father", "पिता", "pita"),
    "younger": ("younger sibling", "छोटे भाई या बहन", "chhote bhai ya behen"),
    "elder": ("older sibling", "बड़े भाई या बहन", "bade bhai ya behen"),
    "child": ("child", "बच्चे", "bachche"), "spouse": ("spouse", "जीवनसाथी", "jeevansaathi"),
}

_WORK = {
    "Sun": ("public administration", "प्रशासन", "public administration"),
    "Moon": ("community outreach", "जनसंपर्क", "community work"),
    "Mars": ("hands-on engineering", "इंजीनियरिंग", "engineering"),
    "Mercury": ("accounting and audit", "लेखा परीक्षण", "accounts aur audit"),
    "Jupiter": ("teaching and training", "अध्यापन", "teaching"),
    "Venus": ("visual design", "डिज़ाइन", "visual design"),
    "Saturn": ("operations planning", "संचालन प्रबंधन", "operations planning"),
}

_SKILL = {
    "Sun": ("getting people to agree on a plan", "सबकी सहमति से योजना बनाना", "sabko ek plan par raazi karna"),
    "Moon": ("noticing when someone needs help before they ask", "बिना कहे किसी की ज़रूरत पहचानना", "bina kahe kisi ki zaroorat samajhna"),
    "Mars": ("finding a fault by trying one change at a time", "एक बार में एक बदलाव करके गड़बड़ी ढूँढना", "ek-ek badlaav karke dikkat dhoondhna"),
    "Mercury": ("spotting where two explanations disagree", "दो तर्कों में अंतर पकड़ना", "do explanations mein farq pakadna"),
    "Jupiter": ("making a hard idea clear through an example", "उदाहरण से मुश्किल बात समझाना", "example se mushkil baat samjhana"),
    "Venus": ("turning a rough idea into something people enjoy using", "कच्चे विचार को सुंदर और उपयोगी रूप देना", "rough idea ko sundar aur useful banana"),
    "Saturn": ("keeping a long project moving after the initial excitement fades", "शुरुआती उत्साह के बाद भी काम पूरा करना", "shuru ka josh kam hone par bhi kaam poora karna"),
}

_TRY = {
    "Sun": ("lead a small group project and delegate one important decision", "समूह में एक काम की ज़िम्मेदारी किसी और को भी दें", "group project mein ek faisla kisi aur ko lene dein"),
    "Moon": ("interview someone and check whether your summary captures what mattered to them", "किसी की बात सुनकर उससे पूछें कि आपका सार सही है या नहीं", "kisi ki baat sunkar unse apni samajh check karein"),
    "Mars": ("build a small model and change one part to improve it", "छोटा मॉडल बनाकर उसका एक हिस्सा सुधारें", "ek chhota model bana kar uska ek hissa sudhaarein"),
    "Mercury": ("compare two accounts of the same event and check where they differ", "एक घटना की दो रिपोर्टों में फ़र्क ढूँढें", "ek ghatna ki do reports mein farq dhoondhein"),
    "Jupiter": ("teach a tricky topic to a friend without using your notes", "बिना नोट्स देखे कोई कठिन विषय दोस्त को समझाएँ", "bina notes dekhe dost ko koi mushkil topic samjhaayein"),
    "Venus": ("redesign a confusing page and see whether a friend can use it unaided", "कठिन पन्ने को सरल बनाकर किसी दोस्त से आज़माने को कहें", "kisi confusing page ko simplify karke dost ko dikhayein"),
    "Saturn": ("split a week-long project into daily steps and track what slips", "एक हफ़्ते के काम को रोज़ के चरणों में बाँटकर देखें", "hafte ke kaam ko daily steps mein baant kar dekhein"),
}

# How a tendency might look in an ordinary interaction. The second column
# of ideas below explores the cost of overusing a strength.
_BEHAVIOUR = {
    "Sun": ("taking the lead when nobody wants to decide", "जब सब हिचकें तो आगे बढ़कर फ़ैसला लेना", "jab sab hichkichayein tab pehla faisla lena"),
    "Moon": ("picking up a change of mood from a small change in tone", "आवाज़ से मन का बदलाव समझ लेना", "awaaz ke utaar-chadhaav se mood samajhna"),
    "Mars": ("tackling a problem straight away, even during a disagreement", "मतभेद के बीच भी तुरंत हल ढूँढना", "bahas mein bhi turant hal dhoondhna"),
    "Mercury": ("asking a string of questions before accepting an explanation", "बात मानने से पहले कई सवाल करना", "koi baat maanne se pehle kai sawaal poochhna"),
    "Jupiter": ("using stories from experience to guide someone", "अपने अनुभव की कहानी से राह दिखाना", "apne tajurbe ki kahani se raasta dikhana"),
    "Venus": ("bringing two people back into conversation after a disagreement", "अनबन के बाद फिर बातचीत शुरू करवाना", "anban ke baad phir se baat shuru karwana"),
    "Saturn": ("checking what a commitment involves before saying yes", "हाँ कहने से पहले ज़िम्मेदारी समझना", "haan kehne se pehle zimmedaari samajhna"),
}
_TENSION = {
    "Sun": ("When challenged, there may be a temptation to take over.", "विरोध पर सब कुछ अपने हाथ में लेने की इच्छा हो सकती है।", "Virodh par saara kaam khud lene ka mann ho sakta hai."),
    "Moon": ("A quiet reply may feel personal even when the other person is simply tired.", "कभी सामने वाले की थकान भी नाराज़गी लग सकती है।", "Kabhi saamne wale ki thakaan bhi naraazgi lag sakti hai."),
    "Mars": ("A quick solution can come across as impatience when someone just wants to be heard.", "कभी सामने वाला बस सुना जाना चाहता है और तुरंत हल देना जल्दबाज़ी लग सकता है।", "Kabhi kisi ko bas suna jaana hota hai aur jaldi solution dena impatience lag sakta hai."),
    "Mercury": ("Under pressure, one more question can delay a decision that is already clear.", "दबाव में एक और सवाल फ़ैसला टाल सकता है।", "Pressure mein ek aur sawaal faisla taal sakta hai."),
    "Jupiter": ("Advice can come a little too soon, before the other person has finished speaking.", "कभी बात पूरी सुने बिना ही सलाह देने की जल्दी हो सकती है।", "Kabhi doosre ki poori baat se pehle hi salaah aa sakti hai."),
    "Venus": ("Keeping the peace can make it harder to say what feels unfair.", "शांति बनाए रखने में कभी अन्याय की बात उठाना कठिन लग सकता है।", "Shaanti banaaye rakhne mein kabhi galat baat par bolna mushkil lag sakta hai."),
    "Saturn": ("A sudden change of plan may take longer to feel comfortable with.", "अचानक बदली योजना के साथ सहज होने में समय लग सकता है।", "Achanak badle plan ke saath comfortable hone mein waqt lag sakta hai."),
}
_FAMILY_SCENE = {
    "Sun": ("might organise everyone when a family decision has stalled", "रुके हुए फ़ैसले में सबको साथ लेकर पहल करना", "atke hue faisle mein sabko saath lekar pehel karna"),
    "Moon": ("might notice a quieter voice at the dinner table and ask about it later", "खाने पर किसी की चुप्पी देखकर बाद में उसका हाल पूछना", "khaane par kisi ki chuppi dekhkar baad mein haal poochhna"),
    "Mars": ("may respond to an upsetting day by asking what can be fixed straight away", "परेशानी सुनते ही तुरंत कोई उपाय ढूँढना", "pareshani sunte hi koi upaay dhoondhna"),
    "Mercury": ("might ask for both sides of a family disagreement before taking a position", "फ़ैसले से पहले घर में दोनों पक्षों को सुनना", "faisle se pehle ghar mein dono taraf ki baat sunna"),
    "Jupiter": ("may give advice by telling a story about a similar choice in the family", "सलाह देते समय परिवार की किसी पुरानी घटना का उदाहरण देना", "salaah dete waqt parivaar ka koi puraana kissa sunaana"),
    "Venus": ("might be the first to invite everyone back to the table after an argument", "अनबन के बाद सबको फिर साथ बैठाने की पहल करना", "anban ke baad sabko phir saath bithaana"),
    "Saturn": ("may show affection by remembering small commitments, like an errand promised days ago", "कई दिन पहले कही छोटी बात भी याद रखकर निभाना", "kai din pehle ki chhoti baat bhi yaad rakhkar nibhaana"),
}
_IMAGES = {
    "Sun": ("a village organiser settling a dispute", "विवाद सुलझाने वाले मुखिया", "vivaad suljhaane wale mukhiya"),
    "Moon": ("a host giving travellers shelter", "यात्रियों को आश्रय देने वाले सेवक", "yaatriyon ko aasra dene wale mezbaan"),
    "Mars": ("a craftsperson repairing tools", "औज़ार सुधारने वाले कारीगर", "auzaar theek karne wale kaarigar"),
    "Mercury": ("a scribe keeping a community’s records", "समाज का लेखा रखने वाले लिपिक", "samaaj ka lekha rakhne wale lekhak"),
    "Jupiter": ("a teacher passing stories on to students", "कथाओं से सिखाने वाले शिक्षक", "kahaniyon se sikhaane wale shikshak"),
    "Venus": ("a musician preserving a local tradition", "लोक परंपरा सँभालने वाले संगीतकार", "lok parampara sambhaalne wale sangeetkaar"),
    "Saturn": ("a builder maintaining roads and wells", "सड़कें और कुएँ सँभालने वाले निर्माता", "sadkein aur kuen sambhaalne wale nirmaata"),
}


def unavailable(lang):
    return ("This reading depends on houses that can change with the birth time. I can’t verify them from the current details, so I’ll leave this open.",
            "इस सवाल के लिए जन्म समय से तय होने वाले भाव ज़रूरी हैं। अभी इनकी पुष्टि नहीं हो पा रही है।",
            "Is sawaal ke liye birth time se nikalne waale houses ki zaroorat hai. Abhi unki pushti nahi ho paa rahi hai.")[lang]


def subject_name(key, lang):
    return _PEOPLE[key][lang]


def planet_name(name, lang):
    return chart_clues._LORD_HI[name] if lang == 1 else name


def work_options(data, lang):
    return tuple(_WORK[p][lang] for p in data.order[:2])


def render(req, data, lang, *, minor=False, student=False, approximate=False, other=False, references=()):
    def say(en, hi, roman):
        return (en, hi, roman)[lang]

    topic, subject = req.topic, req.subject
    h, origin, ruler = data.house, data.origin, planet_name(data.lord, lang)
    people = subject_name(subject, lang) if subject else ""
    a, b = data.order[0], data.order[min(1, len(data.order)-1)]
    prefix = say("With an approximate birth time, this reading is tentative. ",
                 "जन्म समय अनुमानित होने से ये संकेत भी अनिश्चित हैं। ",
                 "Janm ka waqt approximate hai, isliye ye sanket bhi tentative hain. ") if approximate else ""
    basis = say(f"{ruler} rules house {h} in this chart.", f"इस कुंडली में भाव {h} के स्वामी {ruler} हैं।",
                f"Is kundli mein house {h} ke lord {ruler} hain.")
    if req.followup == "miss":
        return say("I missed that. I won’t count it as a match or try to fit your correction back into the reading.",
                   "मेरा अनुमान गलत था। इसे सही नहीं गिनूँगा और आपकी बात को पुरानी व्याख्या से मिलाने की कोशिश नहीं करूँगा।",
                   "Mera andaaza galat tha. Ise sahi nahi ginoonga aur aapki baat ko purani reading mein fit nahi karoonga.")
    if req.followup in ("explain", "chart"):
        if topic == "past_life":
            return prefix + say(
                f"I used the fifth house as a symbol of earlier impressions. Its ruler {ruler} suggested the image of {_IMAGES[a][lang]}. It’s a metaphor, and it can’t verify an earlier identity.",
                f"पाँचवाँ भाव पुराने संस्कारों का प्रतीक माना जाता है। उसके स्वामी {ruler} से {_IMAGES[a][lang]} की छवि ली है। यह केवल रूपक है।",
                f"Paanchva house puraane sanskaaron ka prateek hai. Uske lord {ruler} se {_IMAGES[a][lang]} ki tasveer li. Ye sirf ek misaal hai.")
        if topic == "profession":
            return prefix + say(
                f"I used only the chart open here. I treated house {origin} as the starting point for {'the' if other else 'your'} {people}. Counting it as one, the tenth house lands on house {h}. Its ruler {ruler} is the reason I leaned toward {_WORK[a][lang]}.",
                f"भाव {origin} को पहला मानकर दस गिनने पर भाव {h} आता है। इसके स्वामी {ruler} हैं। इससे काम की प्रकृति का अनुमान मिलता है, पक्का पद या संस्था का नाम नहीं।",
                f"House {origin} se use pehla maan kar das ginne par house {h} aata hai. Uske lord {ruler} hain. Isse kaam ka ek sanket milta hai, exact job ya company nahi.")
        if topic == "nature":
            symbol = planet_name(RELATIONS[subject][1], lang)
            return prefix + say(
                f"I used only the chart open here. For {'the' if other else 'your'} {people}, I read house {h}, ruled by {ruler}, alongside the traditional symbol {symbol}. This describes how the relationship might feel from the chart holder’s side. It can’t establish someone else’s character.",
                f"मैंने सिर्फ यही कुंडली देखी है। {people} के लिए भाव {h}, उसके स्वामी {ruler} और कारक {symbol} को साथ देखा। यह इस रिश्ते का एक पहलू है, किसी के पूरे स्वभाव का प्रमाण नहीं।",
                f"Maine sirf yahi kundli dekhi. {people.capitalize()} ke liye house {h}, uske lord {ruler} aur karaka {symbol} ko saath dekha. Ye rishte ka ek pehlu hai, kisi ki poori personality ka proof nahi.")
        focus = {
            "strengths": say("work and responsibility", "काम और ज़िम्मेदारी", "kaam aur zimmedaari"),
            "personality": say("first reactions", "पहली प्रतिक्रिया", "pehla reaction"),
            "studies": say("how learning starts", "सीखने की शुरुआत", "seekhne ki shuruaat"),
            "relationship": say("partnership", "साझेदारी", "partnership"),
        }[topic]
        return prefix + say(
            f"I looked at house {h} for {focus}. One way to recognise the symbolism of {ruler}, its ruler, is {_SKILL[data.lord][lang]}. See whether that fits your experience.",
            f"मैंने {focus} के लिए भाव {h} देखा। इसके स्वामी {ruler} के आधार पर एक उदाहरण है — {_SKILL[data.lord][lang]}। यह एक संभावित अर्थ है।",
            f"Maine {focus} ke liye house {h} dekha. Uske lord {ruler} se ek example milta hai — {_SKILL[data.lord][lang]}. Ye ek possible meaning hai.")
    if req.followup == "revise":
        if topic == "profession":
            return prefix + say(
                f"For {people}, I’d distinguish the roles by the daily task. Think of {_SKILL[a][lang]} in {_WORK[a][lang]}, compared with {_SKILL[b][lang]} in {_WORK[b][lang]}. I can’t tell which is the actual job.",
                f"{people} के काम को ऐसे समझें — {_WORK[a][lang]} में {_SKILL[a][lang]} और {_WORK[b][lang]} में {_SKILL[b][lang]}। ये संभावनाएँ हैं।",
                f"{people.capitalize()} ke kaam mein farq aise samjhein — {_WORK[a][lang]} mein {_SKILL[a][lang]}, aur {_WORK[b][lang]} mein {_SKILL[b][lang]}. Ye possibilities hain.")
        if topic in ("strengths", "studies"):
            return prefix + say(
                f"Try a different test. This time, {_TRY[b][lang]}. Watch whether you enjoy {_SKILL[b][lang]} enough to do it again without being asked.",
                f"एक दूसरा प्रयोग करें। {_TRY[b][lang]}। देखें कि क्या {_SKILL[b][lang]} इतना अच्छा लगा कि बिना कहे फिर से करना चाहेंगे।",
                f"Ek aur test kijiye. Is baar {_TRY[b][lang]}. Dekhein ki {_SKILL[b][lang]} itna pasand aaya ki bina kahe phir karna chahenge.")
        if topic == "past_life":
            return say(f"Imagine {_IMAGES[a][lang]}. The thread I meant is {_SKILL[a][lang]}. That’s a symbolic connection, not a claim about an actual past identity.",
                       f"{_IMAGES[a][lang]} की कल्पना करें। संकेत {_SKILL[a][lang]} है। यह बस एक प्रतीक है।",
                       f"{_IMAGES[a][lang]} ki kalpana karein. Sanket hai {_SKILL[a][lang]}. Ye bas ek symbol hai.")
        return prefix + say(
            f"A more specific example would be {_SKILL[b][lang]}. One way that could show up is {_BEHAVIOUR[b][lang]}. {_TENSION[b][lang]}",
            f"एक खास उदाहरण है — {_SKILL[b][lang]}। इसे ऐसे पहचान सकते हैं — {_BEHAVIOUR[b][lang]}। {_TENSION[b][lang]}",
            f"Ek specific example hai {_SKILL[b][lang]}. Ise aise pehchaan sakte hain — {_BEHAVIOUR[b][lang]}. {_TENSION[b][lang]}")
    if topic == "profession":
        fields = say(" or ", " या फिर ", " ya phir ").join(work_options(data, lang))
        lead = say("Through this chart", "इस कुंडली के अनुसार", "Is kundli ke hisaab se") if other else say(
            "Through your own chart", "आपकी अपनी कुंडली के अनुसार", "Aapki apni kundli se")
        return prefix + say(
            f"{lead}, I’d consider {fields} for {'the' if other else 'your'} {people}’s work. The stronger theme is {_SKILL[a][lang]}.\n\nCounting ten houses from house {origin} brings me to house {h}, ruled by {ruler}. The exact job is uncertain.",
            f"{lead} {people} के काम में {fields} की संभावना देखूँगा।\n\nभाव {origin} से दसवाँ गिनने पर भाव {h} आता है, जिसके स्वामी {ruler} हैं। इससे सटीक पेशा तय नहीं होता।",
            f"{lead} {people} ke liye {fields} ki possibilities dikhti hain.\n\nHouse {origin} se dasvaan house {h} hai, jiske lord {ruler} hain. Isse exact profession tay nahi hota.")
    if topic == "nature":
        who = ("the " if other else "your ") + people
        return prefix + say(
            f"{who.capitalize()} {_FAMILY_SCENE[a][lang]}. {_TENSION[a][lang]}\n\nI’m reading this relationship through house {h} and its ruler {ruler}. That gives only one perspective on {who}.",
            f"{people} के स्वभाव की एक झलक हो सकती है — {_FAMILY_SCENE[a][lang]}। {_TENSION[a][lang]}\n\nभाव {h} और उसके स्वामी {ruler} से यहाँ रिश्ते का संकेत मिलता है। इससे किसी का पूरा स्वभाव तय नहीं होता।",
            f"{people.capitalize()} ke swabhaav ki ek jhalak ho sakti hai — {_FAMILY_SCENE[a][lang]}. {_TENSION[a][lang]}\n\nHouse {h} aur uske lord {ruler} se rishte ki ek jhalak milti hai. Poori personality tay nahi hoti.")
    if topic == "past_life":
        images = list(dict.fromkeys(_IMAGES[p][lang] for p in (a, b)))
        joined = say(" or ", " या ", " ya ").join(images)
        meaning = say("The useful question is which of those roles still feels familiar today.",
                      "इनमें से किस भूमिका में आज भी अपनापन लगता है?", "Inmein se kaunsa role aaj bhi apna sa lagta hai?")
        if any(r.get("rule") == "agency" for r in references):
            meaning = say("These images leave you free to choose what to carry forward.",
                          "आज क्या अपनाना है, यह आपके हाथ में है।", "Aaj kya apnaana hai, ye aapke haath mein hai.")
        return prefix + say(
            f"A chart can’t establish who someone was in a previous life. Reading the fifth house and its ruler {ruler} symbolically, I picture {joined}. {meaning}",
            f"कुंडली से पिछले जन्म की पहचान साबित नहीं होती। पाँचवें भाव और उसके स्वामी {ruler} को प्रतीक मानें तो {joined} की छवि उभरती है। {meaning}",
            f"Kundli se pichhle janam ki pehchaan prove nahi hoti. Paanchve house aur uske lord {ruler} ko symbol ki tarah dekhein toh {joined} ki tasveer ubharti hai. {meaning}")
    if topic in ("strengths", "studies"):
        skill, act = _SKILL[a][lang], _TRY[a][lang]
        if minor or student or topic == "studies":
            return prefix + say(
                f"A strength worth exploring is {skill}. {basis}\n\nFor a small experiment, {act}. Notice which part feels absorbing even when it gets difficult.",
                f"एक क्षमता आज़माकर देखिए — {skill}। {basis}\n\nएक छोटा प्रयोग करें। {act}। ध्यान दें कि मुश्किल लगने पर भी कौन-सा हिस्सा रोचक लगता है।",
                f"Ek strength explore kijiye — {skill}. {basis}\n\nEk chhota experiment karein. {act.capitalize()}. Dekhein ki mushkil hone par bhi kis hisse mein maza aata hai.")
        return prefix + say(
            f"The first work strength I’d explore is {skill}. One place to use that is {_WORK[a][lang]}. A second direction is {_WORK[b][lang]}, where {_SKILL[b][lang]} matters.\n\n{basis} To test the fit, {act}.",
            f"काम में एक खास क्षमता हो सकती है — {skill}। पहले {_WORK[a][lang]} पर विचार करें। दूसरी दिशा {_WORK[b][lang]} हो सकती है, जहाँ {_SKILL[b][lang]} काम आता है।\n\n{basis} इसे परखने के लिए {act}।",
            f"Kaam mein ek khaas strength ho sakti hai — {skill}. Pehle {_WORK[a][lang]} explore karein. Doosra raasta {_WORK[b][lang]} ho sakta hai, jahaan {_SKILL[b][lang]} kaam aata hai.\n\n{basis} Fit check karne ke liye {act}.")
    if topic == "relationship":
        return prefix + say(f"In a partnership, {_BEHAVIOUR[a][lang]} may matter more than a grand gesture. {_TENSION[b][lang]} {basis}",
                            f"साझेदारी में {_BEHAVIOUR[a][lang]} मायने रख सकता है। {_TENSION[b][lang]} {basis}",
                            f"Rishte mein {_BEHAVIOUR[a][lang]} maayne rakh sakta hai. {_TENSION[b][lang]} {basis}")
    return prefix + say(
        f"One habit to look for is {_BEHAVIOUR[a][lang]}. {_TENSION[b][lang]}\n\nI’m connecting that first reaction with {ruler}, the ruler of the first house. It may come out differently among friends and in unfamiliar company.",
        f"एक आदत पर ध्यान दें — {_BEHAVIOUR[a][lang]}। {_TENSION[b][lang]}\n\nपहले भाव के स्वामी {ruler} को मैं पहली प्रतिक्रिया से जोड़ रहा हूँ। दोस्तों और अनजान लोगों के बीच यह अलग दिख सकती है।",
        f"Ek aadat par gaur karein — {_BEHAVIOUR[a][lang]}. {_TENSION[b][lang]}\n\nPehle house ke lord {ruler} ko main pehle reaction se jod raha hoon. Doston aur anjaan logon ke beech ye farq dikh sakta hai.")
