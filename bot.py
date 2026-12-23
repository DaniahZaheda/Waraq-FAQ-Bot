import re
from functools import lru_cache
from time import monotonic

from whoosh.fields import Schema, TEXT, ID
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import QueryParser, OrGroup
from database import get_faqs

WELCOME = "أهلًا في مكتبة وَرَق! اسأليني عن الدوام، الموقع أو أسعار الطباعة."
ASK = "أي نوع طباعة بدك؟ أبيض وأسود، ملون، أو مخططات A1؟"
FALLBACK = "ما لقيت جواب واضح. جرّبي سؤال عن الدوام، الموقع أو الطباعة."

aliases = {
    "الدوام": "دوام", "دوامكم": "دوام", "دوامكو": "دوام", "بتفتحو": "بتفتحوا",
    "بتسكرو": "بتسكروا", "الجمعه": "دوام", "جمعه": "دوام", "فاتحين": "دوام",
    "موقعكم": "موقع", "الموقع": "موقع", "عنوانكم": "عنوان", "العنوان": "عنوان",
    "الطباعه": "طباعه", "للطباعه": "طباعه", "اطبع": "طباعه", "بتطبعوا": "طباعه",
    "الاسعار": "سعر", "السعر": "سعر", "اسعار": "سعر", "بكم": "سعر", "تكلفه": "سعر",
    "والاسود": "اسود", "واسود": "اسود", "بالالوان": "الوان", "الالوان": "الوان",
    "ملونه": "ملون", "الملون": "ملون", "مخطط": "مخططات", "التوصيل": "توصيل",
    "التجليد": "تجليد", "الدفع": "دفع", "طلاب": "للطلاب", "الطلاب": "للطلاب",
    "ابعت": "ارسل", "الملف": "ملف", "ملفات": "ملف", "pdf": "ملف", "الطلب": "طلب",
}
ignore = "شو كم هل كيف في من علي عندكم بدي قديش ولا وين ممكن لو سمحت مرحبا".split()


def clean(text):
    text = text.lower().translate(str.maketrans("أإآىة", "ااايه"))
    text = re.sub("[ً-ْـ]", "", text)
    words = re.findall("[ء-يa-z0-9]+", text)
    return " ".join(aliases.get(w, w) for w in words if w not in ignore)


# Chapter 16, section 4
def build_faq_index(rows):
    schema = Schema(doc_id=ID(stored=True), question=TEXT(stored=True),
                    answer=TEXT(stored=True))
    index = RamStorage().create_index(schema)
    writer = index.writer()
    for i, (question, answer) in enumerate(rows):
        writer.add_document(doc_id=str(i), question=clean(question), answer=answer)
    writer.commit()
    return index


index = build_faq_index(get_faqs())
parser = QueryParser("question", index.schema, group=OrGroup)


def find_answer(question, threshold=1.0):
    query = parser.parse(clean(question))
    with index.searcher() as searcher:
        results = searcher.search(query, limit=1)
        if not results or results.score(0) < threshold:
            return None
        return results[0]["answer"]


@lru_cache(maxsize=500)
def session(sender):
    return {}


def reply(body, sender):
    state = session(sender)
    text = body.strip().lower().strip("؟!? ")
    if monotonic() - state.get("time", 0) > 600:
        state.clear()
    if text in ("الغاء", "إلغاء", "الغِ", "مسح", "تعديل", "clear"):
        state.clear()
        return WELCOME
    if len(body) > 300 or not re.search(r"[ء-يa-z0-9]", text):
        return "اكتبي سؤال قصير من 1 إلى 300 حرف."
    if text in ("مرحبا", "مرحباً", "سلام", "السلام عليكم", "اهلا", "أهلا", "hi", "hello", "مساعدة"):
        return WELCOME
    first = not state
    state["time"] = monotonic()
    words = set(clean(text).split())
    kinds = words & {"ابيض", "اسود", "ملون", "الوان", "مخططات", "a1"}
    if any(re.fullmatch("a[0-9]+", w) and w not in {"a1", "a4"} for w in words):
        return "المقاسات المتوفرة عندي A4 و A1 فقط. اختاري المقاس والنوع."
    if "a1" in words and "a4" not in words:
        text = "مخططات A1"
        kinds = {"a1"}
    other = {"ملف", "ارسل", "الصيغه", "توصيل", "تجليد", "سكانر",
             "مسح", "خصم", "تجهيز", "دليفري", "دفع", "وقت", "مده"}
    if words & {"طباعه", "سعر", "a4"} and not kinds and not words & other:
        if state.get("kind") and "سعر" in words and "طباعه" not in words:
            text = state["kind"]
        else:
            state["waiting"] = True
            state.pop("kind", None)
            return ASK
    answer = find_answer(text)
    if not answer:
        return ASK if state.get("waiting") else FALLBACK
    state.pop("waiting", None)
    if kinds:
        state["kind"] = " ".join(kinds)
    elif text != state.get("kind"):
        state.pop("kind", None)
    if first and sender.startswith("whatsapp:"):
        return "أهلًا في وَرَق!\n" + answer
    return answer
