"""
Expands clat_legal_reference.json with cases and statute provisions needed
for Batches 2-9 of CLAT Legal Reasoning content.

Idempotent: re-running adds no duplicates (matches by case name / section key).

Usage:
    cd python && uv run python scripts/expand_clat_reference_db.py
"""
import json
from pathlib import Path

REF_PATH = Path(__file__).parent / "clat_legal_reference.json"


# ─── New cases to add ────────────────────────────────────────────────────────

NEW_CASES = [
    # Constitutional Law — Basic Structure / Amendment
    {
        "name": "Kesavananda Bharati v State of Kerala",
        "citation": "(1973) 4 SCC 225",
        "court": "Supreme Court of India",
        "year": 1973,
        "principle": "Parliament's amending power under Article 368 is not unlimited. Parliament cannot amend the Constitution so as to destroy or abrogate its 'basic structure'. The basic structure includes supremacy of the Constitution, rule of law, separation of powers, federalism, secularism, judicial review, and free and fair elections (illustrative, not exhaustive).",
        "topics": ["Constitutional Law", "Amendment Power", "Basic Structure", "Article 368"],
        "verified_source": "indiankanoon.org/doc/257876/"
    },
    {
        "name": "Minerva Mills v Union of India",
        "citation": "(1980) 3 SCC 625",
        "court": "Supreme Court of India",
        "year": 1980,
        "principle": "Struck down clauses (4) and (5) of Article 368 inserted by the 42nd Amendment, which had sought to make amendments unreviewable. Affirmed the harmony between Fundamental Rights and Directive Principles — neither has primacy over the other; together they form the conscience of the Constitution. Limited amending power is part of basic structure.",
        "topics": ["Constitutional Law", "Amendment Power", "Basic Structure", "DPSPs", "Article 368"],
        "verified_source": "indiankanoon.org/doc/1939993/"
    },
    {
        "name": "I.R. Coelho v State of Tamil Nadu",
        "citation": "(2007) 2 SCC 1",
        "court": "Supreme Court of India",
        "year": 2007,
        "principle": "Laws placed in the Ninth Schedule after 24 April 1973 (the date of Kesavananda Bharati) are not immune from judicial review if they violate the basic structure of the Constitution, particularly the rights conferred under Articles 14, 19 and 21.",
        "topics": ["Constitutional Law", "Basic Structure", "Ninth Schedule", "Judicial Review"],
        "verified_source": "indiankanoon.org/doc/322504/"
    },
    {
        "name": "L. Chandra Kumar v Union of India",
        "citation": "(1997) 3 SCC 261",
        "court": "Supreme Court of India",
        "year": 1997,
        "principle": "The power of judicial review vested in the High Courts under Article 226 and the Supreme Court under Article 32 is part of the basic structure of the Constitution. This power cannot be ousted even by a constitutional amendment. Tribunals can act as supplemental, not substitute, bodies for High Courts.",
        "topics": ["Constitutional Law", "Judicial Review", "Basic Structure", "Article 226", "Article 32"],
        "verified_source": "indiankanoon.org/doc/1152518/"
    },

    # Federalism
    {
        "name": "S.R. Bommai v Union of India",
        "citation": "(1994) 3 SCC 1",
        "court": "Supreme Court of India",
        "year": 1994,
        "principle": "Imposition of President's Rule under Article 356 is subject to judicial review. The proclamation can be struck down if found to be issued in mala fide or on wholly irrelevant grounds. Secularism is part of the basic structure. Federalism is a basic feature of the Constitution.",
        "topics": ["Constitutional Law", "Federalism", "Article 356", "Basic Structure", "Secularism"],
        "verified_source": "indiankanoon.org/doc/60799/"
    },
    {
        "name": "State of West Bengal v Union of India",
        "citation": "AIR 1963 SC 1241",
        "court": "Supreme Court of India",
        "year": 1963,
        "principle": "Indian Constitution is not strictly federal but has strong unitary features. Parliament has power to acquire properties of the State for Union purposes — the Centre's authority extends over the entire territory.",
        "topics": ["Constitutional Law", "Federalism", "Centre-State Relations"],
        "verified_source": "indiankanoon.org/doc/1801028/"
    },

    # Reservation / Equality
    {
        "name": "Indra Sawhney v Union of India",
        "citation": "(1992) Supp 3 SCC 217",
        "court": "Supreme Court of India",
        "year": 1992,
        "principle": "Reservation under Article 16(4) is permissible for socially and educationally backward classes. Total reservation should not exceed 50% except in extraordinary circumstances. The 'creamy layer' among OBCs must be excluded from reservation benefits. Reservation cannot be made in promotions (later modified by 77th Amendment).",
        "topics": ["Constitutional Law", "Right to Equality", "Article 16", "Reservation"],
        "verified_source": "indiankanoon.org/doc/1363234/"
    },
    {
        "name": "State of Madras v Champakam Dorairajan",
        "citation": "AIR 1951 SC 226",
        "court": "Supreme Court of India",
        "year": 1951,
        "principle": "Communal Government Order reserving seats in educational institutions on the basis of religion and caste was struck down as violating Article 29(2). The decision led to the First Constitutional Amendment which inserted Article 15(4) permitting special provisions for socially and educationally backward classes.",
        "topics": ["Constitutional Law", "Right to Equality", "Article 15", "Article 29"],
        "verified_source": "indiankanoon.org/doc/149321/"
    },

    # Speech / Press
    {
        "name": "Romesh Thapar v State of Madras",
        "citation": "AIR 1950 SC 124",
        "court": "Supreme Court of India",
        "year": 1950,
        "principle": "Freedom of speech and expression under Article 19(1)(a) includes the freedom to circulate one's views. A ban on the entry and circulation of a journal in a State amounts to a violation of free speech. 'Public order' as a ground of restriction must be narrowly construed; mere disturbance of law and order is insufficient — there must be an aggravated form of public disorder.",
        "topics": ["Constitutional Law", "Freedom of Speech", "Article 19", "Public Order"],
        "verified_source": "indiankanoon.org/doc/456839/"
    },
    {
        "name": "Bennett Coleman & Co v Union of India",
        "citation": "(1972) 2 SCC 788",
        "court": "Supreme Court of India",
        "year": 1973,
        "principle": "Freedom of the press is part of freedom of speech under Article 19(1)(a). Restrictions on newsprint imports and page limits indirectly burdened press freedom and were struck down. The test is the direct and inevitable effect of the restriction on the right.",
        "topics": ["Constitutional Law", "Freedom of Speech", "Press Freedom", "Article 19"],
        "verified_source": "indiankanoon.org/doc/235411/"
    },

    # Modern privacy / autonomy
    {
        "name": "Navtej Singh Johar v Union of India",
        "citation": "(2018) 10 SCC 1",
        "court": "Supreme Court of India",
        "year": 2018,
        "principle": "Section 377 IPC (criminalising consensual same-sex relations between adults) was struck down as violating Articles 14, 15, 19 and 21. Sexual orientation is an intrinsic element of identity, dignity and autonomy under Article 21. Constitutional morality must prevail over majoritarian morality.",
        "topics": ["Constitutional Law", "Right to Equality", "Right to Privacy", "Article 14", "Article 21"],
        "verified_source": "indiankanoon.org/doc/168671544/"
    },
    {
        "name": "Joseph Shine v Union of India",
        "citation": "(2019) 3 SCC 39",
        "court": "Supreme Court of India",
        "year": 2018,
        "principle": "Section 497 IPC (criminalising adultery) was struck down as violating Articles 14, 15 and 21. Treating a married woman as the property of her husband was held to be inconsistent with constitutional morality, dignity and equality.",
        "topics": ["Constitutional Law", "Right to Equality", "Article 14", "Article 21"],
        "verified_source": "indiankanoon.org/doc/42184625/"
    },
    {
        "name": "Shayara Bano v Union of India",
        "citation": "(2017) 9 SCC 1",
        "court": "Supreme Court of India",
        "year": 2017,
        "principle": "The practice of triple talaq (talaq-e-biddat) was struck down as unconstitutional for being arbitrary and violative of Article 14. Personal laws are subject to fundamental rights scrutiny when they involve manifest arbitrariness.",
        "topics": ["Constitutional Law", "Right to Equality", "Personal Law", "Article 14"],
        "verified_source": "indiankanoon.org/doc/115701246/"
    },
    {
        "name": "Indian Young Lawyers Association v State of Kerala",
        "citation": "(2019) 11 SCC 1",
        "court": "Supreme Court of India",
        "year": 2018,
        "principle": "Sabarimala case. Exclusion of women aged 10-50 from the Sabarimala temple held to violate Articles 14, 15, 17 and 25. Devotional practices that exclude on the basis of physiological factors cannot claim protection as 'essential religious practices'. Constitutional morality must prevail.",
        "topics": ["Constitutional Law", "Right to Equality", "Freedom of Religion", "Article 25"],
        "verified_source": "indiankanoon.org/doc/163639357/"
    },
    {
        "name": "Bijoe Emmanuel v State of Kerala",
        "citation": "(1986) 3 SCC 615",
        "court": "Supreme Court of India",
        "year": 1986,
        "principle": "Children of Jehovah's Witnesses faith who refused to sing the National Anthem (but stood respectfully during it) could not be expelled from school. Their religious belief was sincere and they did not show disrespect. Article 25 protects sincerely held religious belief.",
        "topics": ["Constitutional Law", "Freedom of Religion", "Article 25", "Article 19"],
        "verified_source": "indiankanoon.org/doc/1508089/"
    },
    {
        "name": "Rev. Stainislaus v State of Madhya Pradesh",
        "citation": "AIR 1977 SC 908",
        "court": "Supreme Court of India",
        "year": 1977,
        "principle": "Article 25 grants the right to 'propagate' one's religion but does not include a right to convert another person by force, fraud, or allurement. State anti-conversion laws prohibiting forcible conversion are constitutionally valid.",
        "topics": ["Constitutional Law", "Freedom of Religion", "Article 25"],
        "verified_source": "indiankanoon.org/doc/1308071/"
    },
    {
        "name": "Commissioner Hindu Religious Endowments v Lakshmindra Thirtha Swamiar",
        "citation": "AIR 1954 SC 282",
        "court": "Supreme Court of India",
        "year": 1954,
        "principle": "Established the 'essential religious practices' test. The State can regulate secular activities associated with religious practice but cannot interfere with practices that form an essential and integral part of the religion. The court determines what constitutes an essential practice.",
        "topics": ["Constitutional Law", "Freedom of Religion", "Article 25", "Article 26"],
        "verified_source": "indiankanoon.org/doc/659784/"
    },

    # Right to Life expanded
    {
        "name": "Olga Tellis v Bombay Municipal Corporation",
        "citation": "(1985) 3 SCC 545",
        "court": "Supreme Court of India",
        "year": 1985,
        "principle": "The right to livelihood is part of the right to life under Article 21. Eviction of pavement dwellers without notice and without offering alternative arrangements violates Article 21. Procedure under Article 21 must be just, fair and reasonable.",
        "topics": ["Constitutional Law", "Right to Life", "Article 21", "Right to Livelihood"],
        "verified_source": "indiankanoon.org/doc/709776/"
    },
    {
        "name": "Hussainara Khatoon v State of Bihar",
        "citation": "(1980) 1 SCC 81",
        "court": "Supreme Court of India",
        "year": 1979,
        "principle": "Right to a speedy trial is implicit in the right to life and personal liberty under Article 21. Free legal aid to a poor accused who is unable to afford counsel is a fundamental right. Undertrials cannot be detained beyond the maximum period of sentence prescribed for the offence.",
        "topics": ["Constitutional Law", "Right to Life", "Article 21", "Speedy Trial", "Free Legal Aid"],
        "verified_source": "indiankanoon.org/doc/1373167/"
    },
    {
        "name": "D.K. Basu v State of West Bengal",
        "citation": "(1997) 1 SCC 416",
        "court": "Supreme Court of India",
        "year": 1997,
        "principle": "Laid down 11 binding guidelines for arrest and detention to prevent custodial violence — including identification of arresting officer, memo of arrest signed by witness, right to inform a relative, medical examination, etc. Custodial death violates Article 21. Compensation is a public-law remedy.",
        "topics": ["Constitutional Law", "Right to Life", "Article 21", "Arrest", "Custodial Violence"],
        "verified_source": "indiankanoon.org/doc/501198/"
    },
    {
        "name": "Aruna Ramchandra Shanbaug v Union of India",
        "citation": "(2011) 4 SCC 454",
        "court": "Supreme Court of India",
        "year": 2011,
        "principle": "Passive euthanasia (withdrawal of life support from a person in a permanent vegetative state) is permissible in India under strict judicial supervision. Active euthanasia remains illegal. Decision must be made by the High Court after consultation with medical experts.",
        "topics": ["Constitutional Law", "Right to Life", "Article 21", "Euthanasia"],
        "verified_source": "indiankanoon.org/doc/235821/"
    },
    {
        "name": "Common Cause v Union of India",
        "citation": "(2018) 5 SCC 1",
        "court": "Supreme Court of India",
        "year": 2018,
        "principle": "Right to die with dignity is part of Article 21. Recognised the validity of 'living wills' or advance directives. Passive euthanasia permissible subject to safeguards. The court laid down a procedure for advance medical directives.",
        "topics": ["Constitutional Law", "Right to Life", "Article 21", "Euthanasia", "Living Will"],
        "verified_source": "indiankanoon.org/doc/184449972/"
    },

    # Education
    {
        "name": "Mohini Jain v State of Karnataka",
        "citation": "(1992) 3 SCC 666",
        "court": "Supreme Court of India",
        "year": 1992,
        "principle": "Right to education is a fundamental right flowing from the right to life under Article 21. Capitation fees in private medical colleges held to be arbitrary and violative of Article 14.",
        "topics": ["Constitutional Law", "Right to Life", "Article 21", "Right to Education"],
        "verified_source": "indiankanoon.org/doc/40715/"
    },
    {
        "name": "Unni Krishnan J.P. v State of Andhra Pradesh",
        "citation": "(1993) 1 SCC 645",
        "court": "Supreme Court of India",
        "year": 1993,
        "principle": "Modified Mohini Jain. Right to education is a fundamental right but it is not absolute — it is limited by the financial capacity of the State. Free and compulsory education up to 14 years of age is a fundamental right (later codified as Article 21A).",
        "topics": ["Constitutional Law", "Right to Education", "Article 21", "Article 21A"],
        "verified_source": "indiankanoon.org/doc/1775396/"
    },
    {
        "name": "T.M.A. Pai Foundation v State of Karnataka",
        "citation": "(2002) 8 SCC 481",
        "court": "Supreme Court of India",
        "year": 2002,
        "principle": "Religious and linguistic minorities have a fundamental right under Article 30(1) to establish and administer educational institutions. The State can regulate but cannot take over administration. Reservation in unaided minority institutions must be reasonable.",
        "topics": ["Constitutional Law", "Right to Education", "Article 30", "Minority Rights"],
        "verified_source": "indiankanoon.org/doc/12723/"
    },

    # Article 32 / PIL
    {
        "name": "S.P. Gupta v Union of India",
        "citation": "AIR 1982 SC 149",
        "court": "Supreme Court of India",
        "year": 1981,
        "principle": "First Judges Case. Liberalised the rule of locus standi for Public Interest Litigation. Any member of the public acting bona fide can approach the court on behalf of those whose fundamental rights are violated and who, due to poverty or disability, cannot themselves seek the court's intervention.",
        "topics": ["Constitutional Law", "Public Interest Litigation", "Article 32", "Locus Standi"],
        "verified_source": "indiankanoon.org/doc/1294854/"
    },
    {
        "name": "Bandhua Mukti Morcha v Union of India",
        "citation": "(1984) 3 SCC 161",
        "court": "Supreme Court of India",
        "year": 1984,
        "principle": "PIL maintainable for the rights of bonded labourers. The Supreme Court can adopt flexible procedure, appoint commissions to gather evidence. Right to live with human dignity is part of Article 21. Bonded labour violates Articles 21 and 23.",
        "topics": ["Constitutional Law", "Public Interest Litigation", "Article 21", "Article 23"],
        "verified_source": "indiankanoon.org/doc/595099/"
    },
    {
        "name": "People's Union for Democratic Rights v Union of India",
        "citation": "(1982) 3 SCC 235",
        "court": "Supreme Court of India",
        "year": 1982,
        "principle": "PIL on behalf of construction workers in Asian Games projects. Non-payment of minimum wages, employment of children below 14 in construction, and deplorable working conditions violate Articles 14, 21, 23 and 24. 'Forced labour' under Article 23 includes labour for less than minimum wages.",
        "topics": ["Constitutional Law", "Article 23", "Article 24", "Public Interest Litigation"],
        "verified_source": "indiankanoon.org/doc/496663/"
    },
    {
        "name": "M.C. Mehta v Union of India (Taj Trapezium)",
        "citation": "(1997) 2 SCC 353",
        "court": "Supreme Court of India",
        "year": 1996,
        "principle": "PIL on industrial pollution affecting the Taj Mahal. Applied the precautionary principle and polluter pays principle. Industries within the Taj Trapezium Zone directed to switch to natural gas or relocate. Right to clean environment is part of Article 21.",
        "topics": ["Environmental Law", "Article 21", "Public Interest Litigation", "Precautionary Principle"],
        "verified_source": "indiankanoon.org/doc/498566/"
    },

    # Death penalty / sentencing
    {
        "name": "Bachan Singh v State of Punjab",
        "citation": "(1980) 2 SCC 684",
        "court": "Supreme Court of India",
        "year": 1980,
        "principle": "Death penalty is constitutionally valid. It can be imposed only in the 'rarest of rare' cases where the alternative of life imprisonment is unquestionably foreclosed. Court must consider both aggravating and mitigating circumstances of the crime and the criminal.",
        "topics": ["Criminal Law", "Sentencing", "Death Penalty", "Article 21"],
        "verified_source": "indiankanoon.org/doc/545301/"
    },
    {
        "name": "Machhi Singh v State of Punjab",
        "citation": "(1983) 3 SCC 470",
        "court": "Supreme Court of India",
        "year": 1983,
        "principle": "Elaborated the 'rarest of rare' doctrine. Five categories of cases that may warrant death penalty: manner of commission of murder (extremely brutal), motive (totally depraved), anti-social or socially abhorrent nature, magnitude (multiple victims), personality of victim (innocent child, helpless person, public figure).",
        "topics": ["Criminal Law", "Sentencing", "Death Penalty"],
        "verified_source": "indiankanoon.org/doc/545303/"
    },

    # Pre-Maneka (for context)
    {
        "name": "A.K. Gopalan v State of Madras",
        "citation": "AIR 1950 SC 27",
        "court": "Supreme Court of India",
        "year": 1950,
        "principle": "Initially held that 'procedure established by law' under Article 21 means any procedure prescribed by a validly enacted law, however arbitrary. Articles 14, 19 and 21 were held to operate in mutually exclusive spheres. This narrow view was overruled by Maneka Gandhi (1978).",
        "topics": ["Constitutional Law", "Article 21", "Procedure Established by Law"],
        "verified_source": "indiankanoon.org/doc/1857950/"
    },
    {
        "name": "ADM Jabalpur v Shivkant Shukla",
        "citation": "(1976) 2 SCC 521",
        "court": "Supreme Court of India",
        "year": 1976,
        "principle": "Habeas Corpus case. By majority, held that during a proclamation of emergency, the right to move courts for enforcement of fundamental rights including Article 21 stood suspended. Justice H.R. Khanna's lone dissent (that Article 21 cannot be suspended) was vindicated by Puttaswamy (2017), which expressly overruled the majority view.",
        "topics": ["Constitutional Law", "Article 21", "Emergency", "Article 359"],
        "verified_source": "indiankanoon.org/doc/1735815/"
    },

    # ─── Torts ─────────────────────────────────────────────────────────────────
    {
        "name": "Ashby v White",
        "citation": "(1703) 92 ER 126",
        "court": "Queen's Bench (UK)",
        "year": 1703,
        "principle": "Established the doctrine of injuria sine damnum (legal injury without actual damage). Even where no actual damage is suffered, violation of a legal right is itself actionable. The plaintiff was wrongfully prevented from voting; though his preferred candidate won, he could still claim damages.",
        "topics": ["Torts", "Tort Law Basics", "Injuria sine damnum"],
        "verified_source": "Common law landmark — universally cited"
    },
    {
        "name": "Gloucester Grammar School Case",
        "citation": "(1410) Y B 11 Hen IV",
        "court": "Common Bench (UK)",
        "year": 1410,
        "principle": "Established the doctrine of damnum sine injuria (actual damage without legal injury). A new rival school setting up in the same town caused financial loss to the existing school, but no legal right was violated. Lawful competition causing economic harm is not actionable.",
        "topics": ["Torts", "Tort Law Basics", "Damnum sine injuria"],
        "verified_source": "Common law landmark — universally cited"
    },
    {
        "name": "Bhim Singh v State of Jammu and Kashmir",
        "citation": "(1985) 4 SCC 677",
        "court": "Supreme Court of India",
        "year": 1985,
        "principle": "Wrongful arrest and detention of an MLA to prevent him from attending the legislative assembly. Awarded exemplary damages of Rs. 50,000 against the State. Established that violation of fundamental rights by State can attract monetary compensation as a public-law remedy.",
        "topics": ["Torts", "False Imprisonment", "Constitutional Law", "Article 21"],
        "verified_source": "indiankanoon.org/doc/1196556/"
    },
    {
        "name": "Mayor of Bradford v Pickles",
        "citation": "[1895] AC 587",
        "court": "House of Lords (UK)",
        "year": 1895,
        "principle": "A lawful act done with malicious motive does not become unlawful. The defendant lawfully diverted underground water on his own land, even though his sole purpose was to coerce the Corporation into buying his land at a higher price. Motive is generally irrelevant in tort.",
        "topics": ["Torts", "Tort Law Basics", "Malice"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Overseas Tankship (UK) Ltd v Morts Dock & Engineering Co (The Wagon Mound)",
        "citation": "[1961] AC 388",
        "court": "Privy Council",
        "year": 1961,
        "principle": "The test of remoteness of damage in negligence is reasonable foreseeability. A defendant is liable only for damage that a reasonable person could have foreseen as a consequence of the negligent act. Replaced the 'direct consequences' test from Re Polemis.",
        "topics": ["Torts", "Negligence", "Remoteness of Damage", "Foreseeability"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Jacob Mathew v State of Punjab",
        "citation": "(2005) 6 SCC 1",
        "court": "Supreme Court of India",
        "year": 2005,
        "principle": "For criminal liability of a medical professional under negligence, a higher standard than civil negligence is required. Mere lack of necessary care, attention or skill is insufficient — there must be gross negligence or recklessness. The Bolam test (acting in accordance with practice accepted by a responsible body of medical opinion) applies.",
        "topics": ["Torts", "Negligence", "Medical Negligence", "Bolam Test"],
        "verified_source": "indiankanoon.org/doc/871062/"
    },
    {
        "name": "Achutrao Haribhau Khodwa v State of Maharashtra",
        "citation": "(1996) 2 SCC 634",
        "court": "Supreme Court of India",
        "year": 1996,
        "principle": "A surgical mop left inside a patient's body during a sterilisation operation, leading to her death. Res ipsa loquitur applied — the very fact of the mop being left inside raised a presumption of negligence. State held vicariously liable for its hospital staff.",
        "topics": ["Torts", "Negligence", "Medical Negligence", "Res Ipsa Loquitur", "Vicarious Liability"],
        "verified_source": "indiankanoon.org/doc/1352948/"
    },
    {
        "name": "Ratlam Municipal Council v Vardhichand",
        "citation": "(1980) 4 SCC 162",
        "court": "Supreme Court of India",
        "year": 1980,
        "principle": "Public nuisance can be the subject of a complaint by any aggrieved member of the public. Financial inability of the Municipality is not a defence to its statutory duty to abate public nuisance. Pioneered environmental PIL in India.",
        "topics": ["Torts", "Public Nuisance", "Environmental Law", "PIL"],
        "verified_source": "indiankanoon.org/doc/440471/"
    },
    {
        "name": "Donoghue v Folkestone Properties Ltd",
        "citation": "[2003] EWCA Civ 231",
        "court": "Court of Appeal (UK)",
        "year": 2003,
        "principle": "Occupier's liability extends to obvious dangers when the occupier has reason to believe trespassers may take risks. Foreseeability of presence of the entrant is key.",
        "topics": ["Torts", "Negligence", "Occupier's Liability"],
        "verified_source": "Common law standard citation"
    },
    {
        "name": "T.O. Anthony v Karvarnan",
        "citation": "(2008) 3 SCC 748",
        "court": "Supreme Court of India",
        "year": 2008,
        "principle": "Composite negligence: where two or more persons are negligent and the negligence of each contributes to the injury, the plaintiff can recover the entire damages from any one of them. Distinguished from contributory negligence where the plaintiff's own fault contributes.",
        "topics": ["Torts", "Negligence", "Composite Negligence", "Contributory Negligence"],
        "verified_source": "indiankanoon.org/doc/1056712/"
    },
    {
        "name": "Ushaben v Bhagyalaxmi Chitra Mandir",
        "citation": "AIR 1978 Guj 13",
        "court": "Gujarat High Court",
        "year": 1978,
        "principle": "Hurt to religious sentiments by a lawful publication or film is not by itself an actionable tort. The plaintiff cannot get an injunction merely because she finds the contents offensive to her religious sensibility. Defamation requires injury to reputation, not religious feeling.",
        "topics": ["Torts", "Defamation", "Religious Sentiments"],
        "verified_source": "Indian tort law textbook standard citation"
    },

    # ─── Contracts ─────────────────────────────────────────────────────────────
    {
        "name": "Mohori Bibee v Dharmodas Ghose",
        "citation": "(1903) ILR 30 Cal 539",
        "court": "Privy Council",
        "year": 1903,
        "principle": "An agreement entered into by a minor is void ab initio (not merely voidable). Section 11 of the Indian Contract Act requires that a person be of the age of majority to be competent to contract. The doctrine of restitution does not apply against a minor — money lent to a minor cannot be recovered.",
        "topics": ["Contract Law", "Capacity to Contract", "Minor's Contract"],
        "verified_source": "Indian Contract Law landmark — universally cited"
    },
    {
        "name": "Balfour v Balfour",
        "citation": "[1919] 2 KB 571",
        "court": "Court of Appeal (UK)",
        "year": 1919,
        "principle": "Domestic agreements between spouses are presumed not to be intended to create legal relations. A husband's promise to pay his wife a monthly allowance during her stay abroad was not enforceable. Intention to create legal relations is essential to a contract.",
        "topics": ["Contract Law", "Intention to Create Legal Relations"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Felthouse v Bindley",
        "citation": "(1862) 11 CBNS 869",
        "court": "Common Pleas (UK)",
        "year": 1862,
        "principle": "Silence does not amount to acceptance. The offeror cannot impose a contract by saying 'if I hear no more from you, I shall consider the horse mine'. Acceptance must be communicated, except in case of conduct that unequivocally indicates acceptance.",
        "topics": ["Contract Law", "Offer & Acceptance", "Communication of Acceptance"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Powell v Lee",
        "citation": "(1908) 99 LT 284",
        "court": "King's Bench (UK)",
        "year": 1908,
        "principle": "Acceptance must be communicated by an authorised person. The school managers had decided to appoint Powell as headmaster but no formal communication was sent. An unauthorised member's informal communication did not constitute valid acceptance. Mere mental assent is not acceptance.",
        "topics": ["Contract Law", "Offer & Acceptance", "Communication of Acceptance"],
        "verified_source": "Common law standard citation"
    },
    {
        "name": "Adams v Lindsell",
        "citation": "(1818) 106 ER 250",
        "court": "King's Bench (UK)",
        "year": 1818,
        "principle": "Origin of the postal rule. Acceptance is complete the moment the letter of acceptance is posted, not when it is received. The contract is concluded at the place and time of posting. Codified in India under Section 4 of the Indian Contract Act.",
        "topics": ["Contract Law", "Offer & Acceptance", "Postal Rule"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Bhagwandas Goverdhandas Kedia v Girdharilal Parshottamdas",
        "citation": "AIR 1966 SC 543",
        "court": "Supreme Court of India",
        "year": 1966,
        "principle": "The postal rule does not apply to instantaneous communication (telephone, telex, email). For instantaneous modes, the contract is concluded at the place where the acceptance is heard or received, not where it is spoken. Important for jurisdiction.",
        "topics": ["Contract Law", "Offer & Acceptance", "Communication of Acceptance"],
        "verified_source": "indiankanoon.org/doc/1432164/"
    },
    {
        "name": "Hyde v Wrench",
        "citation": "(1840) 49 ER 132",
        "court": "Rolls Court (UK)",
        "year": 1840,
        "principle": "A counter-offer rejects the original offer. Once rejected, the original offer cannot be revived by subsequent acceptance. The defendant offered to sell for £1000; plaintiff counter-offered £950, then accepted £1000. Held: no contract — the counter-offer had killed the original offer.",
        "topics": ["Contract Law", "Offer & Acceptance", "Counter-Offer"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Currie v Misa",
        "citation": "(1875) LR 10 Ex 153",
        "court": "Exchequer Chamber (UK)",
        "year": 1875,
        "principle": "Classic definition of consideration: 'some right, interest, profit, or benefit accruing to the one party, or some forbearance, detriment, loss, or responsibility, given, suffered, or undertaken by the other'. Foundational to the doctrine of consideration.",
        "topics": ["Contract Law", "Consideration"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Chinnayya v Ramayya",
        "citation": "(1882) ILR 4 Mad 137",
        "court": "Madras High Court",
        "year": 1882,
        "principle": "Consideration may move from a person other than the promisee. Under Section 2(d) of the Indian Contract Act, it is sufficient that the consideration is given 'at the desire of the promisor' — even by a third party. The Indian rule differs from English common law.",
        "topics": ["Contract Law", "Consideration", "Privity"],
        "verified_source": "Indian Contract Law standard citation"
    },
    {
        "name": "Hadley v Baxendale",
        "citation": "(1854) 9 Ex 341",
        "court": "Exchequer (UK)",
        "year": 1854,
        "principle": "Damages for breach of contract are recoverable for losses (i) arising naturally in the usual course of things, or (ii) such as may reasonably be supposed to have been in the contemplation of both parties at the time the contract was made. Codified in S.73 of the Indian Contract Act.",
        "topics": ["Contract Law", "Breach", "Damages", "Remoteness"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Hochster v De La Tour",
        "citation": "(1853) 2 E&B 678",
        "court": "Queen's Bench (UK)",
        "year": 1853,
        "principle": "Origin of anticipatory breach. Where a party announces, before the date of performance, that he will not perform the contract, the other party may immediately treat the contract as discharged and sue for damages — without waiting until the date of performance.",
        "topics": ["Contract Law", "Breach", "Anticipatory Breach"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Satyabrata Ghose v Mugneeram Bangur",
        "citation": "AIR 1954 SC 44",
        "court": "Supreme Court of India",
        "year": 1954,
        "principle": "Doctrine of frustration is codified in Section 56 of the Indian Contract Act ('agreement to do an act impossible in itself'). Frustration occurs when the supervening event makes performance radically different from what was undertaken — not merely more onerous. The test is whether the foundation of the contract has been destroyed.",
        "topics": ["Contract Law", "Frustration", "Section 56"],
        "verified_source": "indiankanoon.org/doc/1265715/"
    },
    {
        "name": "Niranjan Shankar Golikari v Century Spinning",
        "citation": "AIR 1967 SC 1098",
        "court": "Supreme Court of India",
        "year": 1967,
        "principle": "Negative covenants restraining an employee from working with a competitor during the term of employment are valid under Section 27 of the Indian Contract Act if they protect a legitimate interest of the employer. Post-employment restraints are presumptively void unless reasonable.",
        "topics": ["Contract Law", "Restraint of Trade", "Section 27"],
        "verified_source": "indiankanoon.org/doc/1683781/"
    },
    {
        "name": "Madhub Chunder v Rajcoomar Doss",
        "citation": "(1874) 14 Beng LR 76",
        "court": "Calcutta High Court",
        "year": 1874,
        "principle": "Section 27 of the Indian Contract Act renders all agreements in restraint of trade void, with limited exceptions. The Indian rule is stricter than English common law — no test of 'reasonableness' applies. Even partial restraints are void unless covered by a statutory exception.",
        "topics": ["Contract Law", "Restraint of Trade", "Section 27"],
        "verified_source": "Indian Contract Law standard citation"
    },

    # ─── Criminal (BNS) ────────────────────────────────────────────────────────
    {
        "name": "Virsa Singh v State of Punjab",
        "citation": "AIR 1958 SC 465",
        "court": "Supreme Court of India",
        "year": 1958,
        "principle": "Established the four-step test for clause 'thirdly' of Section 300 IPC (now S.101 BNS): (i) bodily injury is present, (ii) the nature of the injury is established, (iii) the injury was intended (not accidental), (iv) the injury is sufficient in the ordinary course of nature to cause death. Mens rea need not extend to causing death — only to causing the injury actually inflicted.",
        "topics": ["Criminal Law", "Murder", "Mens Rea", "Section 101 BNS"],
        "verified_source": "indiankanoon.org/doc/1207817/"
    },
    {
        "name": "State of Andhra Pradesh v Rayavarapu Punnayya",
        "citation": "(1976) 4 SCC 382",
        "court": "Supreme Court of India",
        "year": 1976,
        "principle": "Distinguished culpable homicide from murder by degrees of probability of death. Clause-wise analysis of S.299 vs S.300 IPC (now S.100 vs S.101 BNS). Murder is a particular form of culpable homicide that is graver in nature. The key test is whether death was 'likely' (CH) or 'sufficient in the ordinary course of nature' (Murder).",
        "topics": ["Criminal Law", "Culpable Homicide", "Murder"],
        "verified_source": "indiankanoon.org/doc/1716628/"
    },
    {
        "name": "Reg v Govinda (existing — referenced again)",
        "citation": "(1876) ILR 1 Bom 342",
        "court": "Bombay High Court",
        "year": 1876,
        "principle": "Per Justice Melvill: the distinction between culpable homicide and murder lies in the degree of probability of death. CH = death is a likely result; Murder = death is the most probable result.",
        "topics": ["Criminal Law", "Culpable Homicide", "Murder"],
        "verified_source": "Indian criminal law textbook standard"
    },
    {
        "name": "Pyare Lal Bhargava v State of Rajasthan",
        "citation": "AIR 1963 SC 1094",
        "court": "Supreme Court of India",
        "year": 1963,
        "principle": "Theft under Section 378 IPC (now S.303 BNS) is complete the moment the property is moved with dishonest intention, even if the offender intends to return it. Temporary deprivation of possession suffices. The accused, a government servant, removed files temporarily to help a friend — held: theft.",
        "topics": ["Criminal Law", "Theft", "Section 303 BNS", "Property Offences"],
        "verified_source": "indiankanoon.org/doc/1644503/"
    },
    {
        "name": "Yashwant Rao v State of Madhya Pradesh",
        "citation": "(1992) 3 SCC 456",
        "court": "Supreme Court of India",
        "year": 1992,
        "principle": "Right of private defence is preventive, not retributive. The force used must be proportionate to the threat reasonably apprehended. Once the threat ceases, the right ceases. Injuries inflicted after the assailant has been incapacitated go beyond the right of private defence.",
        "topics": ["Criminal Law", "Right of Private Defence", "Proportionality"],
        "verified_source": "Indian criminal law standard citation"
    },
    {
        "name": "R v Dudley and Stephens",
        "citation": "(1884) 14 QBD 273",
        "court": "Queen's Bench Division (UK)",
        "year": 1884,
        "principle": "Necessity is not a defence to murder. Two shipwrecked sailors who killed and ate a cabin boy to survive were convicted of murder. Self-preservation does not justify the taking of an innocent life. Reflected in S.81 IPC (now S.19 BNS) and the limits of general exceptions.",
        "topics": ["Criminal Law", "General Exceptions", "Necessity", "Murder"],
        "verified_source": "Common law landmark"
    },
    {
        "name": "Kishore Singh v State of Rajasthan",
        "citation": "(1981) 1 SCC 503",
        "court": "Supreme Court of India",
        "year": 1981,
        "principle": "Custodial torture by police is a violation of Article 21. The State has a duty to prevent its officers from misusing authority. Police excesses are not protected by S.197 CrPC (now S.218 BNSS) sanction requirement when the act is wholly outside official duty.",
        "topics": ["Criminal Law", "Custodial Violence", "Article 21"],
        "verified_source": "Indian criminal law standard citation"
    },

    # ─── Specific Relief / Family / IP context ────────────────────────────────
    {
        "name": "Mohd. Ahmed Khan v Shah Bano Begum",
        "citation": "(1985) 2 SCC 556",
        "court": "Supreme Court of India",
        "year": 1985,
        "principle": "A divorced Muslim woman is entitled to maintenance under Section 125 CrPC (now S.144 BNSS) beyond the iddat period if she is unable to maintain herself. Personal law does not override the general criminal procedure provision. (Subsequently the Muslim Women (Protection of Rights on Divorce) Act 1986 was enacted in response.)",
        "topics": ["Family Law", "Maintenance", "Personal Law", "Section 125 CrPC"],
        "verified_source": "indiankanoon.org/doc/823221/"
    },
    {
        "name": "Sarla Mudgal v Union of India",
        "citation": "(1995) 3 SCC 635",
        "court": "Supreme Court of India",
        "year": 1995,
        "principle": "A Hindu husband who converts to Islam solely to contract a second marriage — without dissolving the first — commits the offence of bigamy under Section 494 IPC (now S.82 BNS). Conversion does not automatically dissolve the existing Hindu marriage.",
        "topics": ["Family Law", "Bigamy", "Personal Law", "Section 82 BNS"],
        "verified_source": "indiankanoon.org/doc/733037/"
    },
]


# ─── New / expanded statute provisions ───────────────────────────────────────

NEW_STATUTE_PROVISIONS = {
    "constitution_of_india": {
        # Add more articles
        "article_15": {
            "text": "The State shall not discriminate against any citizen on grounds only of religion, race, caste, sex, place of birth or any of them. Special provisions can be made for women, children, and socially and educationally backward classes.",
            "part": "III",
            "subject": "Prohibition of discrimination",
            "source": "legislative.gov.in"
        },
        "article_16": {
            "text": "There shall be equality of opportunity for all citizens in matters relating to employment or appointment to any office under the State. Reservation in favour of any backward class which is not adequately represented in the services may be made.",
            "part": "III",
            "subject": "Equality of opportunity in matters of public employment",
            "source": "legislative.gov.in"
        },
        "article_17": {
            "text": "Untouchability is abolished and its practice in any form is forbidden. The enforcement of any disability arising out of untouchability shall be an offence punishable in accordance with law.",
            "part": "III",
            "subject": "Abolition of untouchability",
            "source": "legislative.gov.in"
        },
        "article_19_2": {
            "text": "Reasonable restrictions on freedom of speech and expression in the interests of sovereignty and integrity of India, security of the State, friendly relations with foreign States, public order, decency or morality, contempt of court, defamation or incitement to an offence.",
            "part": "III",
            "subject": "Reasonable restrictions on Article 19(1)(a)",
            "source": "legislative.gov.in"
        },
        "article_23": {
            "text": "Traffic in human beings and beggar and other similar forms of forced labour are prohibited and any contravention of this provision shall be an offence punishable in accordance with law.",
            "part": "III",
            "subject": "Prohibition of traffic in human beings and forced labour",
            "source": "legislative.gov.in"
        },
        "article_24": {
            "text": "No child below the age of fourteen years shall be employed to work in any factory or mine or engaged in any other hazardous employment.",
            "part": "III",
            "subject": "Prohibition of employment of children in hazardous employment",
            "source": "legislative.gov.in"
        },
        "article_25": {
            "text": "Subject to public order, morality and health, all persons are equally entitled to freedom of conscience and the right freely to profess, practise and propagate religion.",
            "part": "III",
            "subject": "Freedom of conscience and free profession, practice and propagation of religion",
            "source": "legislative.gov.in"
        },
        "article_26": {
            "text": "Subject to public order, morality and health, every religious denomination shall have the right to establish and maintain institutions for religious and charitable purposes, manage its own affairs in matters of religion, own and acquire property, and administer such property in accordance with law.",
            "part": "III",
            "subject": "Freedom to manage religious affairs",
            "source": "legislative.gov.in"
        },
        "article_29": {
            "text": "Any section of citizens having a distinct language, script or culture of its own shall have the right to conserve the same. No citizen shall be denied admission into any educational institution maintained or aided by State funds on grounds only of religion, race, caste, language or any of them.",
            "part": "III",
            "subject": "Protection of interests of minorities",
            "source": "legislative.gov.in"
        },
        "article_30": {
            "text": "All minorities, whether based on religion or language, shall have the right to establish and administer educational institutions of their choice.",
            "part": "III",
            "subject": "Right of minorities to establish and administer educational institutions",
            "source": "legislative.gov.in"
        },
        "article_38": {
            "text": "The State shall strive to promote the welfare of the people by securing and protecting as effectively as it may a social order in which justice, social, economic and political, shall inform all the institutions of the national life.",
            "part": "IV",
            "subject": "State to secure a social order for the promotion of welfare of the people",
            "source": "legislative.gov.in"
        },
        "article_39A": {
            "text": "The State shall secure that the operation of the legal system promotes justice, on a basis of equal opportunity, and shall, in particular, provide free legal aid, by suitable legislation or schemes, to ensure that opportunities for securing justice are not denied to any citizen by reason of economic or other disabilities.",
            "part": "IV",
            "subject": "Equal justice and free legal aid",
            "source": "legislative.gov.in"
        },
        "article_44": {
            "text": "The State shall endeavour to secure for the citizens a uniform civil code throughout the territory of India.",
            "part": "IV",
            "subject": "Uniform civil code",
            "source": "legislative.gov.in"
        },
        "article_48A": {
            "text": "The State shall endeavour to protect and improve the environment and to safeguard the forests and wild life of the country.",
            "part": "IV",
            "subject": "Protection and improvement of environment and safeguarding of forests and wild life",
            "source": "legislative.gov.in"
        },
        "article_51A": {
            "text": "Fundamental duties of citizens — to abide by the Constitution, cherish the noble ideals of the freedom struggle, uphold the sovereignty of India, defend the country, promote harmony, value the composite culture, protect the environment, develop scientific temper, safeguard public property, strive towards excellence, and provide opportunities for education to children between 6 and 14 years.",
            "part": "IVA",
            "subject": "Fundamental duties",
            "source": "legislative.gov.in"
        },
        "article_226": {
            "text": "Notwithstanding anything in Article 32, every High Court shall have power, throughout the territories in relation to which it exercises jurisdiction, to issue to any person or authority, including in appropriate cases, any Government, within those territories directions, orders or writs, including writs in the nature of habeas corpus, mandamus, prohibition, quo warranto and certiorari, or any of them, for the enforcement of any of the rights conferred by Part III and for any other purpose.",
            "part": "VI",
            "subject": "Power of High Courts to issue certain writs",
            "source": "legislative.gov.in"
        },
        "article_352": {
            "text": "If the President is satisfied that a grave emergency exists whereby the security of India or any part thereof is threatened, whether by war or external aggression or armed rebellion, he may, by Proclamation, make a declaration to that effect in respect of the whole of India or such part thereof as may be specified.",
            "part": "XVIII",
            "subject": "Proclamation of Emergency",
            "source": "legislative.gov.in"
        },
        "article_356": {
            "text": "If the President, on receipt of a report from the Governor of a State or otherwise, is satisfied that a situation has arisen in which the Government of the State cannot be carried on in accordance with the provisions of this Constitution, the President may by Proclamation assume to himself all or any of the functions of the Government of the State.",
            "part": "XVIII",
            "subject": "Provisions in case of failure of constitutional machinery in States",
            "source": "legislative.gov.in"
        },
        "article_368": {
            "text": "Notwithstanding anything in this Constitution, Parliament may in exercise of its constituent power amend by way of addition, variation or repeal any provision of this Constitution in accordance with the procedure laid down in this article. (Subject to the basic structure doctrine — Kesavananda Bharati.)",
            "part": "XX",
            "subject": "Power of Parliament to amend the Constitution and procedure therefor",
            "source": "legislative.gov.in"
        },
    },
    "indian_contract_act_1872": {
        "section_2_d": {
            "text": "When, at the desire of the promisor, the promisee or any other person has done or abstained from doing, or does or abstains from doing, or promises to do or to abstain from doing, something, such act or abstinence or promise is called a consideration for the promise.",
            "subject": "Consideration defined"
        },
        "section_11": {
            "text": "Every person is competent to contract who is of the age of majority according to the law to which he is subject, and who is of sound mind, and is not disqualified from contracting by any law to which he is subject.",
            "subject": "Who are competent to contract"
        },
        "section_18": {
            "text": "Misrepresentation means and includes — (1) the positive assertion, in a manner not warranted by the information of the person making it, of that which is not true, though he believes it to be true; (2) any breach of duty which, without an intent to deceive, gains an advantage to the person committing it; (3) causing, however innocently, a party to make a mistake as to the substance of the thing which is the subject of the agreement.",
            "subject": "Misrepresentation defined"
        },
        "section_20": {
            "text": "Where both the parties to an agreement are under a mistake as to a matter of fact essential to the agreement, the agreement is void.",
            "subject": "Agreement void where both parties are under mistake as to matter of fact"
        },
        "section_23": {
            "text": "The consideration or object of an agreement is lawful, unless it is forbidden by law; or is of such a nature that, if permitted, it would defeat the provisions of any law; or is fraudulent; or involves or implies injury to the person or property of another; or the Court regards it as immoral, or opposed to public policy.",
            "subject": "What considerations and objects are lawful, and what not"
        },
        "section_27": {
            "text": "Every agreement by which any one is restrained from exercising a lawful profession, trade or business of any kind, is to that extent void.",
            "subject": "Agreement in restraint of trade void"
        },
        "section_56": {
            "text": "An agreement to do an act impossible in itself is void. A contract to do an act which, after the contract is made, becomes impossible, or, by reason of some event which the promisor could not prevent, unlawful, becomes void when the act becomes impossible or unlawful.",
            "subject": "Agreement to do impossible act / Doctrine of frustration"
        },
        "section_73": {
            "text": "When a contract has been broken, the party who suffers by such breach is entitled to receive, from the party who has broken the contract, compensation for any loss or damage caused to him thereby, which naturally arose in the usual course of things from such breach, or which the parties knew, when they made the contract, to be likely to result from the breach of it. Such compensation is not to be given for any remote and indirect loss or damage sustained by reason of the breach.",
            "subject": "Compensation for loss or damage caused by breach of contract"
        },
        "section_74": {
            "text": "When a contract has been broken, if a sum is named in the contract as the amount to be paid in case of such breach, or if the contract contains any other stipulation by way of penalty, the party complaining of the breach is entitled, whether or not actual damage or loss is proved to have been caused thereby, to receive from the party who has broken the contract reasonable compensation not exceeding the amount so named.",
            "subject": "Compensation for breach of contract where penalty stipulated for"
        },
    },
    "bharatiya_nyaya_sanhita_2023": {
        "section_19": {
            "text": "Nothing is an offence which is done by a person who is justified by law, or who by reason of a mistake of fact and not by reason of a mistake of law, in good faith believes himself to be justified by law, in doing it.",
            "subject": "Act done by a person justified, or by mistake of fact believing himself justified, by law",
            "old_ipc": "Section 76"
        },
        "section_103": {
            "text": "Whoever commits murder shall be punished with death, or imprisonment for life, and shall also be liable to fine.",
            "subject": "Punishment for murder",
            "old_ipc": "Section 302"
        },
        "section_303": {
            "text": "Whoever, intending to take dishonestly any movable property out of the possession of any person without that person's consent, moves that property in order to such taking, is said to commit theft.",
            "subject": "Theft",
            "old_ipc": "Section 378"
        },
        "section_316": {
            "text": "Whoever, being in any manner entrusted with property, or with any dominion over property, dishonestly misappropriates or converts to his own use that property, or dishonestly uses or disposes of that property in violation of any direction of law prescribing the mode in which such trust is to be discharged, commits criminal breach of trust.",
            "subject": "Criminal breach of trust",
            "old_ipc": "Section 405"
        },
        "section_356": {
            "text": "Whoever, by words either spoken or intended to be read, or by signs or by visible representations, makes or publishes any imputation concerning any person intending to harm, or knowing or having reason to believe that such imputation will harm, the reputation of such person, is said to defame that person.",
            "subject": "Defamation",
            "old_ipc": "Section 499"
        },
    },
    "bharatiya_nagarik_suraksha_sanhita_2023": {
        "section_35": {
            "text": "Any police officer may without an order from a Magistrate and without a warrant, arrest any person who has been concerned in any cognizable offence, or against whom a reasonable complaint has been made, or credible information has been received, or a reasonable suspicion exists. For offences punishable up to seven years, the police officer shall record reasons in writing for the arrest. Notice of appearance may be issued in lieu of arrest for offences with maximum punishment up to three years.",
            "subject": "When police may arrest without warrant",
            "old_crpc": "Section 41"
        },
        "section_173": {
            "text": "Every information relating to the commission of a cognizable offence, if given orally to an officer in charge of a police station, shall be reduced to writing by him, and be read over to the informant; and every such information, whether given in writing or reduced to writing as aforesaid, shall be signed by the person giving it, and the substance thereof shall be entered in a book to be kept by such officer in such form as the State Government may prescribe.",
            "subject": "Information in cognizable cases (FIR)",
            "old_crpc": "Section 154"
        },
        "section_180": {
            "text": "Any police officer making an investigation may examine orally any person supposed to be acquainted with the facts and circumstances of the case. Such person shall be bound to answer truly all questions relating to the case, other than questions the answers to which would have a tendency to expose him to a criminal charge or to a penalty or forfeiture.",
            "subject": "Examination of witnesses by police",
            "old_crpc": "Section 161"
        },
        "section_187": {
            "text": "The Magistrate may authorise the detention of the accused person in custody for a term not exceeding fifteen days in the whole; and if the Magistrate is satisfied that adequate grounds exist for doing so, he may authorise the detention beyond fifteen days, otherwise than in police custody, for a total period not exceeding ninety days where the investigation relates to an offence punishable with death, life imprisonment or imprisonment for ten years or more, and sixty days for any other offence.",
            "subject": "Procedure when investigation cannot be completed in twenty-four hours (Remand)",
            "old_crpc": "Section 167"
        },
        "section_193": {
            "text": "Every investigation shall be completed without unnecessary delay. As soon as it is completed, the officer in charge of the police station shall forward to a Magistrate empowered to take cognizance a report (charge sheet) in the form prescribed by the State Government, stating the names of the parties, the nature of the information, the names of persons acquainted with the circumstances of the case, whether any offence appears to have been committed, whether the accused has been arrested, whether he has been released on his bond, and whether he has been forwarded in custody.",
            "subject": "Report of police officer on completion of investigation (Charge sheet)",
            "old_crpc": "Section 173"
        },
        "section_290": {
            "text": "An accused may file an application for plea bargaining in the Court in which such offence is pending for trial, in respect of an offence other than an offence for which the punishment of death or imprisonment for life or for a term exceeding seven years has been provided, and where the offence does not affect the socio-economic condition of the country, or has not been committed against a woman or a child below the age of fourteen years.",
            "subject": "Application for plea bargaining",
            "old_crpc": "Section 265A"
        },
        "section_337": {
            "text": "The Court shall, for the purpose of enabling the accused personally to explain any circumstances appearing in the evidence against him, question him generally on the case after the witnesses for the prosecution have been examined and before he is called on for his defence. No oath shall be administered to the accused, and the accused shall not render himself liable to punishment by refusing to answer such questions, or by giving false answers to them.",
            "subject": "Power to examine the accused",
            "old_crpc": "Section 313"
        },
        "section_478": {
            "text": "When any person other than a person accused of a non-bailable offence is arrested or detained without warrant by an officer in charge of a police station, or appears or is brought before a Court, and is prepared at any time while in the custody of such officer or at any stage of the proceeding before such Court to give bail, such person shall be released on bail.",
            "subject": "In what cases bail to be taken",
            "old_crpc": "Section 436"
        },
        "section_482": {
            "text": "When any person has reason to believe that he may be arrested on an accusation of having committed a non-bailable offence, he may apply to the High Court or the Court of Session for a direction under this section that in the event of such arrest he shall be released on bail. The Court may, after taking into consideration the nature and gravity of the accusation, the antecedents of the applicant, the possibility of fleeing from justice, and whether the accusation has been made with the object of injuring or humiliating the applicant, either reject the application or issue an interim order for the grant of anticipatory bail.",
            "subject": "Direction for grant of bail to person apprehending arrest (Anticipatory Bail)",
            "old_crpc": "Section 438"
        },
    },
    "bharatiya_sakshya_adhiniyam_2023": {
        "section_2": {
            "text": "Definitions — 'Court' includes all Judges and Magistrates and all persons, except arbitrators, legally authorised to take evidence. 'Fact' means and includes anything, state of things, or relation of things, capable of being perceived by the senses, and any mental condition of which any person is conscious. 'Fact in issue' means and includes any fact from which, either by itself or in connection with other facts, the existence, non-existence, nature, or extent of any right, liability, or disability, asserted or denied in any suit or proceeding, necessarily follows.",
            "subject": "Definitions",
            "old_iea": "Section 3"
        },
        "section_23": {
            "text": "When any fact is deposed to as discovered in consequence of information received from a person accused of any offence, in the custody of a police officer, so much of such information, whether it amounts to a confession or not, as relates distinctly to the fact thereby discovered, may be proved.",
            "subject": "How much of information received from accused may be proved",
            "old_iea": "Section 27"
        },
        "section_39": {
            "text": "When the Court has to form an opinion upon a point of foreign law or of science or art, or as to identity of handwriting or finger impressions, the opinions upon that point of persons specially skilled in such foreign law, science or art, or in questions as to identity of handwriting or finger impressions, are relevant facts. Such persons are called experts.",
            "subject": "Opinions of experts",
            "old_iea": "Section 45"
        },
        "section_63": {
            "text": "Notwithstanding anything contained in this Adhiniyam, any information contained in an electronic record which is printed on paper, stored, recorded or copied in optical or magnetic media or semiconductor memory which is produced by a computer (such computer output) shall be deemed to be also a document, if the conditions in this section are satisfied. The conditions include: the computer was used regularly to store or process information for the activities regularly carried out, the information was regularly fed into the computer, the computer was operating properly, and the information is derived from such information so fed. A certificate identifying the electronic record and giving particulars of the device must be produced.",
            "subject": "Admissibility of electronic records",
            "old_iea": "Section 65B"
        },
        "section_104": {
            "text": "Whoever desires any Court to give judgment as to any legal right or liability dependent on the existence of facts which he asserts, must prove that those facts exist. When a person is bound to prove the existence of any fact, it is said that the burden of proof lies on that person.",
            "subject": "Burden of proof",
            "old_iea": "Section 101"
        },
    },
    "digital_personal_data_protection_act_2023": {
        "section_4": {
            "text": "A person may process the personal data of a Data Principal only in accordance with the provisions of this Act and for a lawful purpose, (a) for which the Data Principal has given her consent; or (b) for certain legitimate uses (specified in Section 7).",
            "subject": "Grounds for processing personal data"
        },
        "section_5": {
            "text": "Every request for consent shall be accompanied or preceded by a notice given by the Data Fiduciary to the Data Principal, informing her of the personal data and the purpose for which the same is proposed to be processed, the manner in which she may exercise her rights, and the manner in which she may make a complaint to the Board.",
            "subject": "Notice to Data Principal"
        },
        "section_6": {
            "text": "The consent given by the Data Principal shall be free, specific, informed, unconditional and unambiguous with a clear affirmative action, and shall signify an agreement to the processing of her personal data for the specified purpose and be limited to such personal data as is necessary for such specified purpose. A Data Principal shall have the right to withdraw her consent at any time.",
            "subject": "Consent"
        },
        "section_8": {
            "text": "A Data Fiduciary shall be responsible for complying with the provisions of this Act and the rules made thereunder in respect of any processing undertaken by it or on its behalf by a Data Processor. A Data Fiduciary engaging a Data Processor shall do so only under a valid contract.",
            "subject": "General obligations of Data Fiduciary"
        },
        "section_10": {
            "text": "The Central Government may notify any Data Fiduciary or class of Data Fiduciaries as a Significant Data Fiduciary, on the basis of factors such as the volume and sensitivity of personal data processed, the risk to the rights of Data Principals, potential impact on the sovereignty and integrity of India, risk to electoral democracy, security of the State, and public order. Significant Data Fiduciaries are subject to additional obligations including appointing a Data Protection Officer, conducting periodic audits, and undertaking Data Protection Impact Assessments.",
            "subject": "Significant Data Fiduciary"
        },
        "section_11": {
            "text": "Data Principal shall have the right to obtain from the Data Fiduciary a summary of the personal data being processed and the processing activities undertaken; the identities of all other Data Fiduciaries with whom the personal data has been shared; and any other information related to the personal data of such Data Principal and its processing.",
            "subject": "Right to access information about personal data"
        },
        "section_12": {
            "text": "A Data Principal shall have the right to correction, completion, updating and erasure of her personal data. Upon receiving such request, the Data Fiduciary shall correct the inaccurate or misleading personal data, complete the incomplete personal data, update the personal data, and erase the personal data unless retention is required for the specified purpose or for compliance with any law.",
            "subject": "Right to correction and erasure of personal data"
        },
        "section_16": {
            "text": "The Central Government may, by notification, restrict the transfer of personal data by a Data Fiduciary for processing to such country or territory outside India as may be so notified.",
            "subject": "Processing of personal data outside India"
        },
        "section_18": {
            "text": "The Central Government shall, by notification, establish, for the purposes of this Act, a Board to be called the Data Protection Board of India. The Board shall consist of a Chairperson and such number of other Members as the Central Government may notify.",
            "subject": "Establishment and constitution of the Data Protection Board of India"
        },
        "section_33": {
            "text": "The Board may, after giving the person an opportunity of being heard, impose a monetary penalty for non-compliance, up to a maximum of Rs. 250 crore for failure to take reasonable security safeguards to prevent personal data breach.",
            "subject": "Penalties for non-compliance"
        },
    },
    "juvenile_justice_act_2015": {
        "section_2_12": {
            "text": "'Child in conflict with law' means a child who is alleged or found to have committed an offence and who has not completed eighteen years of age on the date of commission of such offence.",
            "subject": "Definition of Child in Conflict with Law"
        },
        "section_2_33": {
            "text": "'Heinous offences' means the offences for which the minimum punishment under the Indian Penal Code or any other law for the time being in force is imprisonment for seven years or more.",
            "subject": "Definition of heinous offences"
        },
        "section_4": {
            "text": "Notwithstanding anything contained in the Code of Criminal Procedure, 1973, the State Government shall constitute for every district, one or more Juvenile Justice Boards for exercising the powers and discharging its functions relating to children in conflict with law. A Board shall consist of a Metropolitan Magistrate or a Judicial Magistrate of First Class and two social workers, of whom at least one shall be a woman.",
            "subject": "Juvenile Justice Board"
        },
        "section_15": {
            "text": "In case of a heinous offence alleged to have been committed by a child, who has completed or is above the age of sixteen years, the Board shall conduct a preliminary assessment with regard to his mental and physical capacity to commit such offence, ability to understand the consequences of the offence and the circumstances in which he allegedly committed the offence. After preliminary assessment, the Board may pass an order under section 18(3) — that there is a need for trial of the said child as an adult — and transfer the case to the Children's Court.",
            "subject": "Preliminary assessment into heinous offences by Board"
        },
        "section_18": {
            "text": "The Board may pass orders such as: (a) allow the child to go home after advice or admonition by following appropriate inquiry and counselling; (b) direct the child to participate in group counselling; (c) order the child to perform community service; (d) order the child to pay a fine; (e) direct the child to be released on probation of good conduct; (f) direct the child to be sent to a special home for a period not exceeding three years.",
            "subject": "Orders regarding child found to be in conflict with law"
        },
        "section_27": {
            "text": "The State Government shall constitute for every district, one or more Child Welfare Committees for exercising the powers and discharging the duties conferred on such Committees in relation to children in need of care and protection. The Committee shall consist of a Chairperson and four other members, of whom at least one shall be a woman and another, an expert on the matters concerning children.",
            "subject": "Child Welfare Committee"
        },
        "section_94": {
            "text": "Where, based on the appearance of the person, the Committee or the Board is of the opinion that the person brought before it is a child, the Committee or the Board shall record such observation stating the age of the child as nearly as may be and proceed with the inquiry under section 14 or section 36, as the case may be, without waiting for further confirmation of age. In case of doubt, the age may be determined on the basis of the date of birth certificate from the school, or the matriculation certificate, the birth certificate, or in absence of these, ossification test or any other latest medical age determination test conducted on the orders of the Committee or the Board. The benefit of any indeterminate age estimation shall go to the child.",
            "subject": "Presumption and determination of age"
        },
    },
    "pocso_act_2012": {
        "section_3": {
            "text": "A person is said to commit penetrative sexual assault if he penetrates his penis, to any extent, into the vagina, mouth, urethra or anus of a child or makes the child to do so with him or any other person; or inserts, to any extent, any object or a part of the body, not being the penis, into the vagina, the urethra or anus of the child or makes the child to do so with him or any other person; or manipulates any part of the body of the child so as to cause penetration into the vagina, urethra, anus or any part of body of the child or makes the child to do so with him or any other person; or applies his mouth to the penis, vagina, anus, urethra of the child or makes the child to do so to such person or any other person.",
            "subject": "Penetrative sexual assault"
        },
        "section_5": {
            "text": "Whoever commits penetrative sexual assault on a child under aggravating circumstances — including by a police officer, member of armed forces, public servant, manager or staff of a remand home, hospital, educational or religious institution, or where the child is a relative, or where serious bodily harm is caused, or in the course of communal or sectarian violence, or where the offender is in a position of trust or authority — commits aggravated penetrative sexual assault.",
            "subject": "Aggravated penetrative sexual assault"
        },
        "section_7": {
            "text": "Whoever, with sexual intent, touches the vagina, penis, anus or breast of the child or makes the child touch the vagina, penis, anus or breast of such person or any other person, or does any other act with sexual intent which involves physical contact without penetration, is said to commit sexual assault.",
            "subject": "Sexual assault"
        },
        "section_11": {
            "text": "A person is said to commit sexual harassment upon a child when such person with sexual intent — utters any word or makes any sound, or makes any gesture or exhibits any object or part of body with the intention that such word or sound shall be heard, or such gesture or object or part of body shall be seen by the child; or makes a child exhibit his body or any part of his body so as it is seen by such person or any other person; or shows any object to a child in any form for pornographic purposes; or repeatedly or constantly follows or watches or contacts a child either directly or through electronic, digital or any other means; or threatens to use any form of media against a child to depict in an obscene or sexually explicit manner.",
            "subject": "Sexual harassment"
        },
        "section_19": {
            "text": "Notwithstanding anything contained in the Code of Criminal Procedure, 1973, any person, including the child, who has apprehension that an offence under this Act is likely to be committed or has knowledge that such an offence has been committed, shall provide such information to the Special Juvenile Police Unit or the local police. The information so provided shall be ascribed an entry number and recorded in writing and shall be read over to the informant and shall be entered in a book to be kept by the police unit.",
            "subject": "Reporting of offences (Mandatory reporting)"
        },
        "section_21": {
            "text": "Any person, who fails to report the commission of an offence under sub-section (1) of section 19 or section 20 or who fails to record such offence under sub-section (2) of section 19 shall be punished with imprisonment of either description which may extend to six months or with fine or with both.",
            "subject": "Punishment for failure to report or record a case"
        },
        "section_23": {
            "text": "No person shall make any report or present comments on any child from any form of media or studio or photographic facilities without having complete and authentic information, which may have the effect of lowering his reputation or infringing upon his privacy. No reports in any media shall disclose the identity of a child including his name, address, photograph, family details, school, neighbourhood or any other particulars which may lead to disclosure of identity of the child.",
            "subject": "Procedure for media"
        },
        "section_28": {
            "text": "For the purposes of providing a speedy trial, the State Government shall in consultation with the Chief Justice of the High Court, by notification in the Official Gazette, designate for each district, a Court of Session to be a Special Court to try the offences under this Act.",
            "subject": "Designation of Special Courts"
        },
        "section_29": {
            "text": "Where a person is prosecuted for committing or abetting or attempting to commit any offence under sections 3, 5, 7 and 9 of this Act, the Special Court shall presume, that such person has committed or abetted or attempted to commit the offence, as the case may be, unless the contrary is proved.",
            "subject": "Presumption as to certain offences"
        },
        "section_30": {
            "text": "In any prosecution for any offence under this Act which requires a culpable mental state on the part of the accused, the Special Court shall presume the existence of such mental state but it shall be a defence for the accused to prove the fact that he had no such mental state with respect to the act charged as an offence in that prosecution.",
            "subject": "Presumption of culpable mental state"
        },
    },
    "specific_relief_act_1963": {
        "_note": "Specific Relief Act 1963 — civil remedies for breach of contract and infringement of property rights. Major amendment in 2018 made specific performance the rule rather than the exception.",
        "section_10": {
            "text": "The specific performance of a contract shall be enforced by the court subject to the provisions contained in sub-section (2) of section 11, section 14 and section 16. Following the 2018 amendment, specific performance is now the general rule, not a discretionary remedy as before.",
            "subject": "Specific performance in respect of contracts"
        },
        "section_14": {
            "text": "The following contracts cannot be specifically enforced: (a) where a party has obtained substituted performance under section 20; (b) a contract whose performance involves the performance of a continuous duty which the court cannot supervise; (c) a contract which is so dependent on the personal qualifications of the parties that the court cannot enforce specific performance of its material terms; (d) a contract which is in its nature determinable.",
            "subject": "Contracts not specifically enforceable"
        },
        "section_34": {
            "text": "Any person entitled to any legal character, or to any right as to any property, may institute a suit against any person denying, or interested to deny, his title to such character or right, and the court may in its discretion make therein a declaration that he is so entitled. No further relief is necessary unless consequential relief is sought.",
            "subject": "Discretion of court as to declaration of status or right"
        },
        "section_36": {
            "text": "Preventive relief is granted at the discretion of the court by injunction, temporary or perpetual.",
            "subject": "Preventive relief how granted"
        },
        "section_38": {
            "text": "Subject to the other provisions contained in or referred to by this Chapter, a perpetual injunction may be granted to the plaintiff to prevent the breach of an obligation existing in his favour, whether expressly or by implication. When such obligation arises from contract, the court shall be guided by the rules and provisions contained in Chapter II of this Act.",
            "subject": "Perpetual injunctions when granted"
        },
    },
    "patents_act_1970": {
        "_note": "Patents Act 1970 — primary legislation governing patents in India. Amended significantly in 2005 to comply with TRIPS.",
        "section_2_1_j": {
            "text": "'Invention' means a new product or process involving an inventive step and capable of industrial application.",
            "subject": "Definition of invention"
        },
        "section_3": {
            "text": "What are not inventions — frivolous inventions; inventions contrary to public order or morality; mere discovery of a scientific principle; mere discovery of a new form of a known substance which does not result in enhancement of efficacy; mere arrangement or rearrangement of known devices; methods of agriculture or horticulture; methods of treatment of human beings or animals; plants and animals other than micro-organisms; mathematical methods, business methods, computer programmes per se, algorithms; literary, artistic or aesthetic creations; mere schemes or rules of mental act; presentation of information; topography of integrated circuits; traditional knowledge.",
            "subject": "What are not inventions"
        },
        "section_48": {
            "text": "Subject to the other provisions contained in this Act and the conditions specified in section 47, a patent granted under this Act shall confer upon the patentee — where the subject matter of the patent is a product, the exclusive right to prevent third parties from making, using, offering for sale, selling or importing for those purposes that product in India; where the subject matter of the patent is a process, the exclusive right to prevent third parties from using, offering for sale, selling or importing for those purposes the product obtained directly by that process in India.",
            "subject": "Rights of patentees"
        },
        "section_53": {
            "text": "Subject to the provisions of this Act, the term of every patent granted shall be twenty years from the date of filing of the application for the patent.",
            "subject": "Term of patent"
        },
    },
    "copyright_act_1957": {
        "_note": "Copyright Act 1957 — primary legislation governing copyright in India.",
        "section_13": {
            "text": "Copyright shall subsist throughout India in the following classes of works — (a) original literary, dramatic, musical and artistic works; (b) cinematograph films; (c) sound recordings.",
            "subject": "Works in which copyright subsists"
        },
        "section_14": {
            "text": "'Copyright' means the exclusive right to do or authorise the doing of certain acts in respect of a work or any substantial part thereof — to reproduce the work, issue copies of the work, perform the work in public, communicate the work to the public, make any cinematograph film or sound recording in respect of the work, make any translation of the work, make any adaptation of the work.",
            "subject": "Meaning of copyright"
        },
        "section_17": {
            "text": "The author of a work shall be the first owner of the copyright therein. Provided that, in the case of a literary, dramatic or artistic work made by the author in the course of his employment by the proprietor of a newspaper, magazine or similar periodical, the said proprietor shall be the first owner of the copyright in the work.",
            "subject": "First owner of copyright"
        },
        "section_22": {
            "text": "Copyright shall subsist in any literary, dramatic, musical or artistic work (other than a photograph) published within the lifetime of the author until sixty years from the beginning of the calendar year next following the year in which the author dies.",
            "subject": "Term of copyright in published literary, dramatic, musical and artistic works"
        },
        "section_51": {
            "text": "Copyright in a work shall be deemed to be infringed when any person, without a licence granted by the owner of the copyright or the Registrar of Copyrights or in contravention of the conditions of a licence so granted, does anything the exclusive right to do which is by this Act conferred upon the owner of the copyright.",
            "subject": "When copyright infringed"
        },
        "section_52": {
            "text": "Certain acts not to be infringement of copyright — fair dealing with a work for the purposes of private use including research; criticism or review; the reporting of current events and current affairs; the reproduction of any work for the purpose of judicial proceeding; the reproduction or publication of a work in a publication prepared for the use of educational institutions.",
            "subject": "Certain acts not to be infringement of copyright (Fair dealing)"
        },
    },
    "trade_marks_act_1999": {
        "_note": "Trade Marks Act 1999 — primary legislation for registration and protection of trade marks in India.",
        "section_2_1_zb": {
            "text": "'Trade mark' means a mark capable of being represented graphically and which is capable of distinguishing the goods or services of one person from those of others and may include shape of goods, their packaging and combination of colours.",
            "subject": "Definition of trade mark"
        },
        "section_9": {
            "text": "The trade marks which are devoid of any distinctive character; or which consist exclusively of marks or indications which may serve in trade to designate the kind, quality, quantity, intended purpose, values, geographical origin or the time of production of the goods or rendering of the service or other characteristics of the goods or service; or which consist exclusively of marks or indications which have become customary in the current language or in the bona fide and established practices of the trade, shall not be registered.",
            "subject": "Absolute grounds for refusal of registration"
        },
        "section_11": {
            "text": "A trade mark shall not be registered if, because of its identity with an earlier trade mark and similarity of goods or services, or its similarity to an earlier trade mark and identity or similarity of goods or services, there exists a likelihood of confusion on the part of the public, which includes the likelihood of association with the earlier trade mark.",
            "subject": "Relative grounds for refusal of registration"
        },
        "section_29": {
            "text": "A registered trade mark is infringed by a person who, not being a registered proprietor or a person using by way of permitted use, uses in the course of trade, a mark which is identical with, or deceptively similar to, the trade mark in relation to goods or services in respect of which the trade mark is registered and in such manner as to render the use of the mark likely to be taken as being used as a trade mark.",
            "subject": "Infringement of registered trade marks"
        },
    },
    "hindu_marriage_act_1955": {
        "_note": "Hindu Marriage Act 1955 — applies to Hindus, Buddhists, Jains and Sikhs. Codifies law on marriage, divorce and related matters.",
        "section_5": {
            "text": "A marriage may be solemnised between any two Hindus, if the following conditions are fulfilled — (i) neither party has a spouse living at the time of the marriage; (ii) at the time of the marriage, neither party is incapable of giving a valid consent due to unsoundness of mind or has been suffering from mental disorder; (iii) the bridegroom has completed the age of twenty-one years and the bride, the age of eighteen years; (iv) the parties are not within the degrees of prohibited relationship; (v) the parties are not sapindas of each other.",
            "subject": "Conditions for a Hindu marriage"
        },
        "section_13": {
            "text": "Any marriage solemnised may, on a petition presented by either the husband or the wife, be dissolved by a decree of divorce on grounds including — adultery; cruelty (physical or mental); desertion for a continuous period of not less than two years; conversion to another religion; unsoundness of mind; suffering from a virulent and incurable form of leprosy or venereal disease; renouncing the world; presumption of death after seven years.",
            "subject": "Divorce"
        },
        "section_13B": {
            "text": "Subject to the provisions of this Act, a petition for divorce may be presented to the District Court by both the parties to a marriage together, on the ground that they have been living separately for a period of one year or more, that they have not been able to live together and that they have mutually agreed that the marriage should be dissolved.",
            "subject": "Divorce by mutual consent"
        },
    },
    "muslim_personal_law_application_act_1937": {
        "_note": "Shariat Application Act 1937 — applies Muslim personal law to Muslims in matters of marriage, divorce, maintenance, inheritance and succession.",
    },
    "indian_succession_act_1925": {
        "_note": "Indian Succession Act 1925 — governs succession (testamentary and intestate) for persons not governed by personal laws (e.g., Christians, Parsis). Hindus governed by Hindu Succession Act 1956; Muslims by Shariat.",
        "section_30": {
            "text": "A person is deemed to die intestate in respect of all property of which he has not made a testamentary disposition which is capable of taking effect.",
            "subject": "As to what property deceased considered to die intestate"
        },
    },
    "environment_protection_act_1986": {
        "section_15": {
            "text": "Whoever fails to comply with or contravenes any of the provisions of this Act, or the rules made or orders or directions issued thereunder, shall, in respect of each such failure or contravention, be punishable with imprisonment for a term which may extend to five years, or with fine which may extend to one lakh rupees, or with both, and in case the failure or contravention continues, with additional fine which may extend to five thousand rupees for every day during which such failure or contravention continues after the conviction for the first such failure or contravention.",
            "subject": "Penalty for contravention of the provisions of the Act"
        },
    },
    "water_act_1974": {
        "_note": "Water (Prevention and Control of Pollution) Act 1974 — establishes Central and State Pollution Control Boards. Primary legislation for water pollution control.",
        "section_24": {
            "text": "No person shall knowingly cause or permit any poisonous, noxious or polluting matter, as determined in accordance with such standards as may be laid down by the State Board, to enter (whether directly or indirectly) into any stream or well or sewer or on land.",
            "subject": "Prohibition on use of stream or well for disposal of polluting matter"
        },
    },
    "air_act_1981": {
        "_note": "Air (Prevention and Control of Pollution) Act 1981 — primary legislation for air pollution control. Empowers State Boards to declare air pollution control areas.",
        "section_21": {
            "text": "No person shall, without the previous consent of the State Board, establish or operate any industrial plant in an air pollution control area.",
            "subject": "Restrictions on use of certain industrial plants"
        },
    },
}


# ─── Merge logic ─────────────────────────────────────────────────────────────

def main():
    with open(REF_PATH) as f:
        ref = json.load(f)

    # Track existing case names (lowercased) for dedup
    existing_case_names = {c["name"].lower().strip() for c in ref.get("cases", [])}

    new_cases_added = 0
    for case in NEW_CASES:
        if case["name"].lower().strip() in existing_case_names:
            continue
        ref["cases"].append(case)
        existing_case_names.add(case["name"].lower().strip())
        new_cases_added += 1

    # Merge statute provisions
    new_provisions_added = 0
    new_statutes_added = 0
    for statute_key, provisions in NEW_STATUTE_PROVISIONS.items():
        if statute_key not in ref["statutes"]:
            ref["statutes"][statute_key] = {}
            new_statutes_added += 1
        for prov_key, prov_value in provisions.items():
            if prov_key not in ref["statutes"][statute_key]:
                ref["statutes"][statute_key][prov_key] = prov_value
                new_provisions_added += 1

    # Bump version + add expansion log
    ref["metadata"]["version"] = "2.0"
    ref["metadata"]["expanded"] = "2026-05-07"
    ref["metadata"]["coverage"] = "Full CLAT UG Legal Reasoning curriculum — Const Law, Torts, Contracts, Criminal Law (BNS), CrimPro (BNSS), Evidence (BSA), DPDPA, JJ Act, POCSO, IP, Family Law, Environmental Law"

    with open(REF_PATH, "w") as f:
        json.dump(ref, f, indent=2, ensure_ascii=False)

    print(f"Cases: +{new_cases_added} (total now {len(ref['cases'])})")
    print(f"Statutes: +{new_statutes_added} new statute groups")
    print(f"Provisions: +{new_provisions_added} new section entries")
    print(f"Wrote: {REF_PATH}")


if __name__ == "__main__":
    main()
