"""Built-in list of widely recognised publication venues, used to flag "published in a top venue".

This is a convenience list compiled by the Priorscope authors from commonly cited venue lists. It is NOT an
official or complete ranking, it is biased toward computer science and general science, and fields rank venues
differently. Edit the list below to suit your field; every other number in the app comes from code, and the
flag is always shown together with the venue name so you can judge it yourself."""
from __future__ import annotations

import re

# (canonical name, kind, area, match phrases, exact_only)
# exact_only: the whole venue string must equal one phrase (for short generic names like "Nature").
_V: list[tuple[str, str, str, tuple[str, ...], bool]] = [
    # --- machine learning / AI
    ("NeurIPS", "conference", "ml", ("neurips", "neural information processing systems", "nips"), False),
    ("ICML", "conference", "ml", ("icml", "international conference on machine learning"), False),
    ("ICLR", "conference", "ml", ("iclr", "international conference on learning representations"), False),
    ("AAAI", "conference", "ai", ("aaai", "aaai conference on artificial intelligence"), False),
    ("IJCAI", "conference", "ai", ("ijcai", "international joint conference on artificial intelligence"), False),
    ("AISTATS", "conference", "ml", ("aistats", "artificial intelligence and statistics"), False),
    ("UAI", "conference", "ai", ("uai", "uncertainty in artificial intelligence"), False),
    ("COLT", "conference", "ml", ("colt", "conference on learning theory"), False),
    ("KDD", "conference", "data", ("kdd", "knowledge discovery and data mining"), False),
    ("TMLR", "journal", "ml", ("tmlr", "transactions on machine learning research"), False),
    ("JMLR", "journal", "ml", ("jmlr", "journal of machine learning research"), False),
    ("Artificial Intelligence (journal)", "journal", "ai", ("artificial intelligence",), True),
    ("Machine Learning (journal)", "journal", "ml", ("machine learning",), True),
    # --- vision / graphics
    ("CVPR", "conference", "cv", ("cvpr", "computer vision and pattern recognition"), False),
    ("ICCV", "conference", "cv", ("iccv", "international conference on computer vision"), False),
    ("ECCV", "conference", "cv", ("eccv", "european conference on computer vision"), False),
    ("TPAMI", "journal", "cv", ("tpami", "pattern analysis and machine intelligence"), False),
    ("IJCV", "journal", "cv", ("ijcv", "international journal of computer vision"), False),
    ("IEEE Transactions on Image Processing", "journal", "cv", ("transactions on image processing",), False),
    ("SIGGRAPH", "conference", "graphics", ("siggraph",), False),
    ("ACM Transactions on Graphics", "journal", "graphics", ("transactions on graphics",), False),
    ("MICCAI", "conference", "medical", ("miccai", "medical image computing and computer assisted intervention"), False),
    ("IEEE Transactions on Medical Imaging", "journal", "medical", ("transactions on medical imaging",), False),
    ("Medical Image Analysis", "journal", "medical", ("medical image analysis",), False),
    # --- NLP / speech
    ("ACL", "conference", "nlp", ("acl", "association for computational linguistics"), False),
    ("EMNLP", "conference", "nlp", ("emnlp", "empirical methods in natural language processing"), False),
    ("NAACL", "conference", "nlp", ("naacl",), False),
    ("EACL", "conference", "nlp", ("eacl",), False),
    ("COLING", "conference", "nlp", ("coling",), False),
    ("Transactions of the ACL", "journal", "nlp", ("transactions of the association for computational linguistics", "tacl"), False),
    ("Computational Linguistics", "journal", "nlp", ("computational linguistics",), True),
    ("Interspeech", "conference", "speech", ("interspeech",), False),
    ("ICASSP", "conference", "speech", ("icassp",), False),
    # --- information retrieval / web / data
    ("SIGIR", "conference", "ir", ("sigir",), False),
    ("The Web Conference (WWW)", "conference", "web", ("the web conference", "world wide web conference", "www"), False),
    ("WSDM", "conference", "ir", ("wsdm",), False),
    ("CIKM", "conference", "ir", ("cikm",), False),
    ("RecSys", "conference", "ir", ("recsys", "recommender systems"), False),
    ("SIGMOD", "conference", "db", ("sigmod",), False),
    ("VLDB", "conference", "db", ("vldb", "very large data bases"), False),
    ("ICDE", "conference", "db", ("icde",), False),
    ("ICDM", "conference", "data", ("icdm",), False),
    # --- robotics / control
    ("ICRA", "conference", "robotics", ("icra", "international conference on robotics and automation"), False),
    ("IROS", "conference", "robotics", ("iros", "intelligent robots and systems"), False),
    ("RSS", "conference", "robotics", ("robotics science and systems",), False),
    ("CoRL", "conference", "robotics", ("corl", "conference on robot learning"), False),
    ("IEEE Transactions on Robotics", "journal", "robotics", ("transactions on robotics",), False),
    ("International Journal of Robotics Research", "journal", "robotics", ("international journal of robotics research",), False),
    ("Science Robotics", "journal", "robotics", ("science robotics",), False),
    ("IEEE Transactions on Automatic Control", "journal", "control", ("transactions on automatic control",), False),
    ("Automatica", "journal", "control", ("automatica",), True),
    # --- systems / networks / security / architecture / theory / languages / SE
    ("SOSP", "conference", "systems", ("sosp",), False),
    ("OSDI", "conference", "systems", ("osdi",), False),
    ("NSDI", "conference", "systems", ("nsdi",), False),
    ("EuroSys", "conference", "systems", ("eurosys",), False),
    ("USENIX ATC", "conference", "systems", ("usenix annual technical conference", "usenix atc"), False),
    ("SIGCOMM", "conference", "networks", ("sigcomm",), False),
    ("MobiCom", "conference", "networks", ("mobicom",), False),
    ("INFOCOM", "conference", "networks", ("infocom",), False),
    ("ISCA", "conference", "architecture", ("isca", "international symposium on computer architecture"), False),
    ("MICRO", "conference", "architecture", ("international symposium on microarchitecture",), False),
    ("ASPLOS", "conference", "architecture", ("asplos",), False),
    ("IEEE S&P", "conference", "security", ("ieee symposium on security and privacy", "security and privacy"), False),
    ("USENIX Security", "conference", "security", ("usenix security",), False),
    ("CCS", "conference", "security", ("acm conference on computer and communications security", "ccs"), False),
    ("NDSS", "conference", "security", ("ndss", "network and distributed system security"), False),
    ("STOC", "conference", "theory", ("stoc", "symposium on theory of computing"), False),
    ("FOCS", "conference", "theory", ("focs", "foundations of computer science"), False),
    ("SODA", "conference", "theory", ("symposium on discrete algorithms",), False),
    ("PLDI", "conference", "pl", ("pldi",), False),
    ("POPL", "conference", "pl", ("popl", "principles of programming languages"), False),
    ("ICSE", "conference", "se", ("icse", "international conference on software engineering"), False),
    ("FSE", "conference", "se", ("esec fse", "foundations of software engineering"), False),
    ("CHI", "conference", "hci", ("human factors in computing systems", "acm chi"), False),
    ("UIST", "conference", "hci", ("uist",), False),
    ("Journal of the ACM", "journal", "cs", ("journal of the acm",), False),
    ("Communications of the ACM", "journal", "cs", ("communications of the acm",), False),
    ("Nature Machine Intelligence", "journal", "ml", ("nature machine intelligence",), False),
    # --- engineering / signal / energy
    ("IEEE Transactions on Signal Processing", "journal", "signal", ("transactions on signal processing",), False),
    ("IEEE Transactions on Information Theory", "journal", "signal", ("transactions on information theory",), False),
    ("IEEE Journal on Selected Areas in Communications", "journal", "networks", ("selected areas in communications",), False),
    ("IEEE Transactions on Neural Networks and Learning Systems", "journal", "ml", ("neural networks and learning systems",), False),
    ("IEEE Transactions on Geoscience and Remote Sensing", "journal", "remote-sensing", ("geoscience and remote sensing",), False),
    ("Remote Sensing of Environment", "journal", "remote-sensing", ("remote sensing of environment",), False),
    ("Joule", "journal", "energy", ("joule",), True),
    ("Nature Energy", "journal", "energy", ("nature energy",), False),
    # --- general science / life science / medicine / physics / chemistry
    ("Nature", "journal", "science", ("nature",), True),
    ("Science", "journal", "science", ("science",), True),
    ("Cell", "journal", "science", ("cell",), True),
    ("PNAS", "journal", "science", ("proceedings of the national academy of sciences", "pnas"), False),
    ("Nature Communications", "journal", "science", ("nature communications",), False),
    ("Science Advances", "journal", "science", ("science advances",), False),
    ("Nature Methods", "journal", "life", ("nature methods",), False),
    ("Nature Biotechnology", "journal", "life", ("nature biotechnology",), False),
    ("Nature Medicine", "journal", "medical", ("nature medicine",), False),
    ("NEJM", "journal", "medical", ("new england journal of medicine", "nejm"), False),
    ("The Lancet", "journal", "medical", ("the lancet", "lancet"), True),
    ("JAMA", "journal", "medical", ("jama", "journal of the american medical association"), True),
    ("BMJ", "journal", "medical", ("bmj", "british medical journal"), True),
    ("Physical Review Letters", "journal", "physics", ("physical review letters",), False),
    ("Reviews of Modern Physics", "journal", "physics", ("reviews of modern physics",), False),
    ("Journal of the American Chemical Society", "journal", "chemistry", ("journal of the american chemical society", "jacs"), False),
    ("Angewandte Chemie", "journal", "chemistry", ("angewandte chemie",), False),
    ("Annals of Mathematics", "journal", "math", ("annals of mathematics",), False),
    ("Econometrica", "journal", "economics", ("econometrica",), True),
    ("American Economic Review", "journal", "economics", ("american economic review",), True),
]

_AREAS = sorted({v[2] for v in _V})


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9&]+", " ", (s or "").lower())).strip()


_PATTERNS = []
for _name, _kind, _area, _phr, _exact in _V:
    _PATTERNS.append((_name, _kind, _area, _exact, tuple(_norm(x) for x in _phr)))


def classify(venue: str) -> dict:
    """{"name", "kind", "area", "top"} for a raw venue string. top is True only for venues on the built-in list."""
    v = _norm(venue)
    if not v:
        return {"name": "", "kind": "unknown", "area": "", "top": False}
    if re.search(r"\barxiv\b|\bcorr\b|preprint|ssrn|biorxiv|medrxiv|researchgate", v):
        return {"name": venue, "kind": "preprint", "area": "", "top": False}
    for name, kind, area, exact, phrases in _PATTERNS:
        for ph in phrases:
            if (exact and v == ph) or (not exact and re.search(rf"(?<![a-z0-9]){re.escape(ph)}(?![a-z0-9])", v)):
                return {"name": name, "kind": kind, "area": area, "top": True}
    k = "conference" if re.search(r"proceedings|conference|workshop|symposium", v) else "journal"
    return {"name": venue, "kind": k, "area": "", "top": False}


def areas() -> list[str]:
    return _AREAS
