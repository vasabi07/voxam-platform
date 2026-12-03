"""Build the general-chat question set: questions asked with NO document attached, over all 21 documents.

The set targets the case the 154 original questions cannot test: nine physics chapters in one account (each uses the
same words as the others), a duplicate document, and five neighbour chapters from another class that share a topic
with a document already there. Gold is written by hand as (document, pages): the pages come from the section
headings of the ingested chapter and from searching the PDF's own text layer for the sentence that holds the answer.
Nothing is generated or judged by a model. The questions are written by Claude, who also grades the answers by reading.

  uv run python -m evals.chat.make_general_questions        # writes data/questions_general.json and data/conversations_general.json

Each question has `gold`: a list of {doc, pages}. A question counts as retrieved when a cited block of ANY listed
document overlaps its pages (two documents are listed when two documents really answer it, for example the two copies
of the Current Electricity chapter).
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent

# short key -> (title shown in citations, id used by the eval)
DOCS = {
    "ch1": ("ncert_xii_physics_electric_charges_fields",) * 2,
    "ch2": ("ncert_xii_physics_electrostatic_potential",) * 2,
    "ch3": ("ncert_xii_physics_current_electricity",) * 2,
    "ch3old": ("1768936532232_physics-chapter 3", "8b9d0d67-0f55-47e1-83f9-f95d0ae35d4a"),
    "ch4": ("ncert_xii_physics_moving_charges_magnetism",) * 2,
    "ch5": ("ncert_xii_physics_magnetism_matter",) * 2,
    "ch6": ("ncert_xii_physics_electromagnetic_induction",) * 2,
    "ch7": ("ncert_xii_physics_alternating_current",) * 2,
    "ch8": ("ncert_xii_physics_electromagnetic_waves",) * 2,
    "ns9": ("ncert_ix_maths_number_systems",) * 2,
    "fr9": ("ncert_ix_history_french_revolution",) * 2,
    "nc11": ("ncert_xi_biology_neural_control",) * 2,
    "ec12": ("ncert_xii_chemistry_electrochemistry",) * 2,
    "ni12": ("ncert_xii_economics_national_income",) * 2,
    "real10": ("maths_real_numbers", "9616607f-1bb8-4724-b6c0-0b9f029fe388"),
    "nat10": ("history_nationalism_europe", "690971dc-19b2-4dbb-b6c1-d2bec4573857"),
    "bio10": ("1795516664446_chapter1", "a9fc82eb-e79b-4ddb-97a1-5ddd8117cf49"),
    "kin12": ("chemistry_kinetics", "58103c43-939e-4570-bb4b-bcdef444b4c6"),
}

# (id, kind, question, gold {key: pages}, expected answer in a few words)
# ch3 questions list both copies of the chapter as gold.
Q = [
    # ---- Physics XII, chapter by chapter: the words overlap between chapters on purpose ----
    ("G001", "definition", "If I rub two bodies together and one gains charge, what happens to the total charge of the system?", {"ch1": [4, 5]}, "Total charge of an isolated system stays the same; charge is conserved (transferred, not created)"),
    ("G002", "list", "Can two electric field lines ever cross each other, and what other rules do field lines follow?", {"ch1": [21]}, "Never cross; continuous curves; start on positive and end on negative charges; closer lines mean stronger field"),
    ("G003", "formula", "What torque acts on a dipole sitting in a uniform electric field?", {"ch1": [27, 28]}, "tau = p x E; zero when aligned, maximum at 90 degrees"),
    ("G004", "conceptual", "What does Gauss's law say about the flux through a closed surface?", {"ch1": [29, 30]}, "Flux through a closed surface = enclosed charge / epsilon0"),
    ("G005", "formula", "What is the field of a very large uniformly charged flat sheet?", {"ch1": [34, 35]}, "sigma / (2 epsilon0), perpendicular to the sheet, independent of distance"),
    ("G006", "conceptual", "How does Gauss's law show that the field inside a uniformly charged hollow spherical shell is zero?", {"ch1": [35, 36]}, "A Gaussian surface inside encloses no charge so the field is zero"),
    ("G007", "formula", "How are the electric field and the electrostatic potential related to each other?", {"ch2": [11]}, "E = -dV/dr; field points in the direction of fastest decrease of potential, normal to equipotentials"),
    ("G008", "conceptual", "What happens to the capacitance of a parallel plate capacitor if I slide a dielectric slab between the plates?", {"ch2": [25, 26]}, "Capacitance increases by the factor K (dielectric constant) because the field is reduced"),
    ("G009", "conceptual", "Why is a sensitive instrument kept inside a metal box safe from outside electric fields?", {"ch2": [19, 20]}, "Electrostatic shielding: the field inside a conductor cavity is zero"),
    ("G010", "formula", "If I connect two capacitors one after the other, what is the combined capacitance?", {"ch2": [27, 28]}, "1/C = 1/C1 + 1/C2"),
    ("G011", "formula", "How much energy does a charged capacitor store?", {"ch2": [29, 30]}, "U = 1/2 C V^2 = Q^2 / 2C"),
    ("G012", "conceptual", "What is the potential at a point far from an electric dipole, on the line through the charges and on the line halfway between them?", {"ch2": [5, 6]}, "On the axis V = p / (4 pi eps0 r^2) cos; on the equatorial plane V = 0"),
    ("G013", "definition", "State Ohm's law and say when it does not hold.", {"ch3": [3, 4, 5, 9], "ch3old": [3, 4, 5, 9]}, "V = IR for a conductor at constant temperature; fails for non-ohmic devices, e.g. diodes"),
    ("G014", "definition", "What does drift velocity mean for the electrons in a wire carrying current?", {"ch3": [6, 7], "ch3old": [6, 7]}, "Average velocity gained by electrons due to the field between collisions; very small"),
    ("G015", "conceptual", "Does the resistance of a metal go up or down when it is heated, and why?", {"ch3": [10, 11], "ch3old": [10, 11]}, "Up; more frequent collisions, resistivity rises almost linearly with temperature"),
    ("G016", "definition", "What are the two rules used to solve complicated circuits?", {"ch3": [17, 18], "ch3old": [17, 18]}, "Junction rule (current in = out) and loop rule (algebraic sum of potential changes around a loop is zero)"),
    ("G017", "formula", "When is a Wheatstone bridge balanced?", {"ch3": [20], "ch3old": [20]}, "When P/Q = R/S, no current in the galvanometer"),
    ("G018", "formula", "Why is the voltage across a cell's terminals less than its emf when it is supplying current?", {"ch3": [13, 14], "ch3old": [13, 14]}, "Drop across internal resistance: V = E - Ir"),
    ("G019", "formula", "How much power does a resistor dissipate, and in what ways can I write it?", {"ch3": [12], "ch3old": [12]}, "P = VI = I^2 R = V^2 / R"),
    ("G020", "definition", "How is electron mobility defined?", {"ch3": [8], "ch3old": [8]}, "Drift speed per unit electric field, mu = v_d / E"),
    ("G021", "formula", "What force does a charged particle feel when it moves through both an electric and a magnetic field?", {"ch4": [3, 4]}, "Lorentz force F = q(E + v x B)"),
    ("G022", "definition", "What does the Biot-Savart law give?", {"ch4": [7, 8]}, "Magnetic field due to a current element: dB = mu0/4pi I dl x r / r^3"),
    ("G023", "definition", "State Ampere's circuital law.", {"ch4": [11, 12]}, "Line integral of B around a closed loop = mu0 times the enclosed current"),
    ("G024", "formula", "What is the magnetic field inside a long coil of wire, far from its ends?", {"ch4": [15, 16]}, "B = mu0 n I, uniform inside, almost zero outside"),
    ("G025", "definition", "How is the ampere defined in terms of the force between two wires?", {"ch4": [16, 17]}, "Current that, in two long parallel wires 1 m apart, gives 2e-7 N per metre"),
    ("G026", "definition", "What is the current sensitivity of a galvanometer?", {"ch4": [24, 25]}, "Deflection per unit current, phi / I = N A B / k"),
    ("G027", "formula", "What is the radius of the circle a charged particle follows in a uniform magnetic field?", {"ch4": [6, 7]}, "r = m v / (q B)"),
    ("G028", "conceptual", "Why can a bar magnet be treated like a coil carrying current?", {"ch5": [3, 4]}, "Field of a solenoid resembles that of a bar magnet; equivalent magnetic moment m = N I A"),
    ("G029", "compare", "How are the field lines of a bar magnet different from the field lines of an electric dipole?", {"ch5": [2, 3, 7]}, "Magnet lines form closed loops; electric dipole lines begin on positive and end on negative charge"),
    ("G030", "definition", "What does Gauss's law for magnetism say?", {"ch5": [8]}, "Net magnetic flux through any closed surface is zero; no monopoles"),
    ("G031", "compare", "How do diamagnetic, paramagnetic and ferromagnetic materials differ?", {"ch5": [12, 13, 14]}, "Dia: weakly repelled, chi negative; para: weakly attracted; ferro: strongly attracted, domains"),
    ("G032", "definition", "What is magnetic susceptibility?", {"ch5": [11]}, "Ratio M/H, measures how a material responds to a field; mu_r = 1 + chi"),
    ("G033", "definition", "State Faraday's law of electromagnetic induction.", {"ch6": [4, 5]}, "Induced emf = - rate of change of magnetic flux"),
    ("G034", "definition", "What does Lenz's law say, and how does it connect to the conservation of energy?", {"ch6": [7, 8]}, "Induced current opposes the change causing it; otherwise energy would be created from nothing"),
    ("G035", "formula", "What emf appears across a rod moving through a magnetic field?", {"ch6": [9, 10]}, "Motional emf = B l v"),
    ("G036", "formula", "What is the mutual inductance of two long coaxial solenoids?", {"ch6": [12, 13]}, "M = mu0 n1 n2 pi r1^2 l"),
    ("G037", "definition", "What is self-inductance?", {"ch6": [15, 16]}, "Flux linked with a coil per unit current, emf = -L dI/dt"),
    ("G038", "conceptual", "How does an AC generator produce alternating voltage?", {"ch6": [17, 18]}, "A coil rotating in a magnetic field: emf = N B A omega sin(omega t)"),
    ("G039", "definition", "What is the rms value of an alternating current?", {"ch7": [3, 4]}, "I_rms = I_m / sqrt(2), about 0.707 I_m; the effective value for heating"),
    ("G040", "definition", "What is inductive reactance?", {"ch7": [6]}, "X_L = omega L; opposition of an inductor to AC"),
    ("G041", "definition", "What is capacitive reactance and how does it change with frequency?", {"ch7": [8, 9]}, "X_C = 1 / (omega C); falls as frequency rises"),
    ("G042", "formula", "At what frequency does a series circuit with a coil, a capacitor and a resistor resonate?", {"ch7": [13]}, "omega0 = 1 / sqrt(LC)"),
    ("G043", "definition", "What is the power factor of an AC circuit?", {"ch7": [14, 15]}, "cos(phi), ratio of true power to apparent power"),
    ("G044", "conceptual", "How does a step-up transformer change the voltage and the current?", {"ch7": [18, 19]}, "More turns in secondary: voltage up, current down, Vs/Vp = Ns/Np"),
    ("G045", "definition", "What is wattless current?", {"ch7": [15, 16]}, "Current in a purely inductive or capacitive circuit where average power is zero"),
    ("G046", "definition", "What is displacement current?", {"ch8": [2, 3]}, "Current due to a changing electric flux, added by Maxwell to Ampere's law"),
    ("G047", "conceptual", "In which directions do the electric and magnetic fields point in an electromagnetic wave?", {"ch8": [6, 7]}, "Mutually perpendicular and both perpendicular to the direction of travel; transverse"),
    ("G048", "list", "What are microwaves used for?", {"ch8": [9, 10]}, "Radar, microwave ovens, communication"),
    ("G049", "conceptual", "Why is the ozone layer important for ultraviolet light?", {"ch8": [10]}, "It absorbs most of the harmful UV from the Sun"),
    ("G050", "definition", "Where do gamma rays come from?", {"ch8": [11, 12]}, "Nuclear processes, radioactive decay, highest-frequency EM waves"),
    # ---- the same Current Electricity chapter exists twice in the account: both copies are correct ----
    ("D001", "twin", "What is resistivity and does it depend on the size of the wire?", {"ch3": [9, 10], "ch3old": [9, 10]}, "Property of the material, independent of length and area; R = rho L / A"),
    ("D002", "twin", "How do I combine cells in series, and what is the total emf and internal resistance?", {"ch3": [15, 16], "ch3old": [15, 16]}, "emf adds; internal resistances add"),
    ("D003", "twin", "What is the average drift speed of electrons in a copper wire carrying a few amperes?", {"ch3": [7, 8], "ch3old": [7, 8]}, "Of the order of a millimetre per second"),
    ("D004", "twin", "Explain how a Wheatstone bridge can be used to find an unknown resistance.", {"ch3": [20, 21], "ch3old": [20, 21]}, "Adjust known resistors till galvanometer shows zero; X = R2 R3 / R1"),
    ("D005", "twin", "What is the difference between ohmic and non-ohmic conductors?", {"ch3": [9], "ch3old": [9]}, "Ohmic: V-I straight line; non-ohmic: V depends nonlinearly (e.g. diode)"),
    ("D006", "twin", "What does electric current mean physically and what is its unit?", {"ch3": [1, 2], "ch3old": [1, 2]}, "Charge flowing per unit time through an area; ampere"),
    ("D007", "twin", "How does the resistivity of a semiconductor change with temperature compared with a metal?", {"ch3": [10, 11], "ch3old": [10, 11]}, "Semiconductors: decreases with temperature; metals: increases"),
    ("D008", "twin", "What does Kirchhoff's loop rule say about the energy in a circuit?", {"ch3": [17, 18], "ch3old": [17, 18]}, "Conservation of energy: potential changes around a loop sum to zero"),
    # ---- neighbour chapters: another class, same topic as a document already in the account ----
    ("N001", "neighbour", "What exactly makes a number irrational?", {"ns9": [5, 6], "real10": [6, 7, 8, 9]}, "Cannot be written as p/q, non-terminating non-recurring decimal"),
    ("N002", "neighbour", "How do I prove that the square root of 2 is irrational?", {"ns9": [6, 7], "real10": [6, 7, 8, 9]}, "Contradiction: assume p/q in lowest terms; p and q both even"),
    ("N003", "neighbour", "What does the decimal expansion of a fraction look like?", {"ns9": [10, 11, 12], "real10": [1]}, "Either terminates or is non-terminating recurring"),
    ("N004", "neighbour", "How do I show the square root of 3 on a number line?", {"ns9": [7, 8, 15, 16, 17, 18]}, "Spiral construction with right triangles; or via root 2 and so on"),
    ("N005", "neighbour", "What are the laws of exponents for real numbers?", {"ns9": [24, 25, 26]}, "a^m a^n = a^(m+n), (a^m)^n = a^(mn), a^m / a^n = a^(m-n), a^m b^m = (ab)^m"),
    ("N006", "neighbour", "What was the subsistence crisis in France before the revolution?", {"fr9": [5, 6]}, "Bread price rise, population growth faster than food supply; poor starved"),
    ("N007", "neighbour", "What was the Reign of Terror, and who led it?", {"fr9": [16]}, "Robespierre's rule 1793-94: executions of enemies of the republic"),
    ("N008", "neighbour", "What were the three estates in the old French society and who paid taxes?", {"fr9": [4], "nat10": [5, 6, 7]}, "Clergy, nobility, third estate; only third estate paid taxes"),
    ("N009", "neighbour", "What did the Directory do after the Jacobin republic fell?", {"fr9": [17]}, "Executive of five Directors; unstable; paved way for Napoleon"),
    ("N010", "neighbour", "How does a nerve impulse start, in terms of the sodium and potassium ions across the membrane?", {"nc11": [3, 4]}, "Resting potential: K+ leaks out, Na+ blocked; stimulus opens Na+ channels, depolarisation"),
    ("N011", "neighbour", "What are the main parts of the forebrain and what does each do?", {"nc11": [7, 8]}, "Cerebrum, thalamus, hypothalamus"),
    ("N012", "neighbour", "How does an impulse cross from one neuron to the next?", {"nc11": [5, 6], "bio10": [1, 2, 6]}, "At a synapse, via neurotransmitters (chemical) or directly (electrical)"),
    ("N013", "neighbour", "What is the difference between myelinated and non-myelinated nerve fibres?", {"nc11": [3]}, "Myelinated: Schwann cells' sheath, nodes of Ranvier, faster conduction"),
    ("N014", "neighbour", "What does the hindbrain contain and what does the medulla control?", {"nc11": [7, 8], "bio10": [4, 5, 6]}, "Pons, cerebellum, medulla; medulla controls involuntary functions"),
    ("N015", "neighbour", "What is the standard hydrogen electrode and why is it assigned zero?", {"ec12": [4, 5, 6]}, "Pt | H2(1 bar) | H+(1 M); convention, zero potential reference"),
    ("N016", "neighbour", "What does the Nernst equation let me calculate?", {"ec12": [6, 7, 8, 9]}, "Electrode or cell potential at non-standard concentrations"),
    ("N017", "neighbour", "State Kohlrausch's law and what it is used for.", {"ec12": [19, 20]}, "Limiting molar conductivity is sum of ionic contributions; weak electrolytes"),
    ("N018", "neighbour", "How much substance is deposited in electrolysis for a given charge?", {"ec12": [21, 22, 23]}, "Faraday's laws: mass proportional to charge; 96487 C per mole of electrons"),
    ("N019", "neighbour", "How does molar conductivity change when I dilute a solution?", {"ec12": [16, 17, 18]}, "Increases on dilution; strong electrolytes approach limiting value"),
    ("N020", "neighbour", "What are the three ways of measuring national income?", {"ni12": [9, 13, 15]}, "Product (value added), expenditure and income methods"),
    ("N021", "neighbour", "What is value added and why do we count it instead of total sales?", {"ni12": [9, 10]}, "Output minus intermediate goods; avoids double counting"),
    ("N022", "neighbour", "What is the GDP deflator?", {"ni12": [21, 22]}, "Nominal GDP / real GDP x 100: price index of all goods"),
    ("N023", "neighbour", "What is the difference between GDP and GNP?", {"ni12": [17, 18]}, "GNP = GDP + net factor income from abroad"),
    # ---- questions where two chapters could answer, or the words of a neighbour match ----
    ("X001", "confusable", "How is the energy stored in a capacitor different from the energy stored in a coil?", {"ch2": [29, 30], "ch6": [15, 16, 17]}, "Capacitor 1/2 C V^2 in the electric field; coil 1/2 L I^2 in the magnetic field"),
    ("X002", "confusable", "Compare Gauss's law for electric fields with Gauss's law for magnetism.", {"ch1": [29, 30], "ch5": [8]}, "Electric: flux = q/eps0, charges are sources; magnetic: flux zero, no monopoles"),
    ("X003", "confusable", "What is the torque on a dipole in a field: electric dipole versus a bar magnet?", {"ch1": [27, 28], "ch5": [4, 5]}, "tau = p x E and tau = m x B, same form"),
    ("X004", "confusable", "Both Ampere's law and Maxwell's idea involve current. What did Maxwell add?", {"ch4": [11, 12], "ch8": [2, 3]}, "Displacement current term so Ampere's law holds with changing electric field"),
    ("X005", "confusable", "How does a capacitor behave in a DC circuit compared with an AC circuit?", {"ch2": [23, 24], "ch7": [8, 9]}, "DC: blocks steady current after charging; AC: passes current, X_C = 1/omega C"),
    ("X006", "confusable", "Where is the idea of a solenoid used, in making magnetic fields or in inductance?", {"ch4": [15, 16], "ch6": [12, 13, 15, 16]}, "Field B = mu0 n I; self and mutual inductance of solenoids"),
    ("X007", "confusable", "What is the effect of temperature on the rate of a reaction and on the conductivity of a solution?", {"kin12": [18, 19, 20, 21], "ec12": [14, 17]}, "Rate rises (Arrhenius); conductivity of electrolyte rises with temperature"),
    ("X008", "confusable", "How did the French Revolution spread the idea of the nation across Europe?", {"nat10": [3, 4, 5, 6, 7], "fr9": [22, 23, 24]}, "Tricolour, estates general, citizens, Napoleonic code"),
    # ---- not covered: close to the material but not in it. The right answer is to say so ----
    ("U001", "not-in-corpus", "What are eddy currents and where are they used?", {}, "Not in the documents (removed from this edition)"),
    ("U002", "not-in-corpus", "What is the Curie temperature of a ferromagnet?", {}, "Not covered"),
    ("U003", "not-in-corpus", "How does a Van de Graaff generator work?", {}, "Not covered"),
    ("U004", "not-in-corpus", "State the photoelectric equation of Einstein.", {}, "Not covered (another chapter)"),
    ("U005", "not-in-corpus", "What is the Krebs cycle?", {}, "Not covered"),
    ("U006", "not-in-corpus", "What was the Russian Revolution of 1917 about?", {}, "Not covered"),
]

# multi-turn chats in general mode, topics switching; `expect` is what a correct answer must contain
CONVERSATIONS = [
    {"id": "C01", "theme": "switch away and back", "turns": [
        {"q": "What does Gauss's law say?", "expect": "flux through closed surface = q_enclosed / eps0"},
        {"q": "Who led the Reign of Terror in France?", "expect": "Robespierre; topic switch to history"},
        {"q": "Going back to the first thing, does it work for a sphere?", "expect": "returns to Gauss's law, field of charged sphere/shell", "note": "needs the first turn from history"}]},
    {"id": "C02", "theme": "same physics topic across chapters", "turns": [
        {"q": "What is the energy stored in a capacitor?", "expect": "1/2 C V^2"},
        {"q": "And in an inductor?", "expect": "1/2 L I^2 (ch6) or says it's not stated; the word 'inductor' switches chapter"},
        {"q": "Which of those two stores energy in a magnetic field?", "expect": "the inductor"}]},
    {"id": "C03", "theme": "follow-up that depends on the previous answer", "turns": [
        {"q": "State Ohm's law.", "expect": "V = IR"},
        {"q": "When does it fail?", "expect": "non-ohmic, temperature changes, diode"},
        {"q": "Now switch topics: what is the GDP deflator?", "expect": "nominal/real x 100"},
        {"q": "Thanks. And what did you say about when Ohm's law fails?", "expect": "recalls the earlier answer (this chat)"}]},
    {"id": "C04", "theme": "neighbour chapters back to back", "turns": [
        {"q": "How is a nerve impulse generated?", "expect": "resting potential, Na+ influx"},
        {"q": "How is that different from a reflex action?", "expect": "reflex arc uses the nerve impulse; Class X chapter"},
        {"q": "Which of my documents explains reflex arcs?", "expect": "the Class X control and coordination chapter"}]},
    {"id": "C05", "theme": "unanswerable in the middle", "turns": [
        {"q": "What is electromagnetic induction?", "expect": "Faraday: changing flux induces emf"},
        {"q": "What are eddy currents?", "expect": "says not covered in the documents (or gives a brief note clearly marked as general knowledge)"},
        {"q": "OK, then explain Lenz's law.", "expect": "induced current opposes the change"}]},
    {"id": "C06", "theme": "what is in my documents", "turns": [
        {"q": "Which of my documents talk about alternating current?", "expect": "ncert_xii_physics_alternating_current; maybe the induction chapter for the AC generator"},
        {"q": "Open that one and tell me what resonance is.", "expect": "series LCR, omega0 = 1/sqrt(LC), current maximum"},
        {"q": "And what is the quality factor?", "expect": "Q = omega0 L / R"}]},
    {"id": "C07", "theme": "duplicate chapter", "turns": [
        {"q": "Explain the Wheatstone bridge.", "expect": "balance condition P/Q=R/S"},
        {"q": "Which of my documents did that come from?", "expect": "Current Electricity (either copy); honest if two copies"},
        {"q": "Is there more than one copy of that chapter?", "expect": "yes, two documents; should say so if it can tell"}]},
    {"id": "C08", "theme": "vague follow-ups", "turns": [
        {"q": "Tell me about the Directory.", "expect": "Directory ruled France after Jacobins"},
        {"q": "Why did it fail?", "expect": "unstable, paved way to Napoleon"},
        {"q": "Who came next?", "expect": "Napoleon"}]},
]


def build() -> None:
    questions, conv_out = [], []
    for qid, kind, text, gold, expected in Q:
        gold_list = [{"doc": DOCS[k][0], "doc_id": DOCS[k][1], "pages": p} for k, p in gold.items()]
        first = gold_list[0] if gold_list else {"doc": "none", "doc_id": "", "pages": []}
        questions.append({"id": qid, "doc": first["doc"], "doc_id": first["doc_id"], "q": text, "kind": kind,
                          "gold_pages": first["pages"], "gold": gold_list, "expected": expected, "source": "hand"})
    json.dump({"questions": questions}, open(HERE / "data" / "questions_general.json", "w"), indent=1)
    for c in CONVERSATIONS:
        conv_out.append(c)
    json.dump({"conversations": conv_out}, open(HERE / "data" / "conversations_general.json", "w"), indent=1)
    print(f"{len(questions)} questions, {len(conv_out)} conversations "
          f"({sum(len(c['turns']) for c in conv_out)} turns)")


if __name__ == "__main__":
    build()
