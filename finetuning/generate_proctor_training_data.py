"""
Generate synthetic training data for the VOXAM Socratic exam proctor fine-tune.

Output: training_data.jsonl  (~1,350 rows)
        eval_data.jsonl      (~150 rows)

No external API calls. Pure combinatorial assembly from hardcoded seeds + CLAT JSON files.

Run from repo root:
    python finetuning/generate_proctor_training_data.py
"""

import json
import random
import uuid
import os
from pathlib import Path

random.seed(42)

SCRIPTS_DIR = Path(__file__).parent.parent / "python" / "scripts"
OUT_DIR = Path(__file__).parent

# ---------------------------------------------------------------------------
# TOOL DEFINITIONS — match exam_agent.py exactly
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "advance_to_next_question",
            "description": (
                "Signal to move to the next question. "
                "PRECONDITION: You must have asked at least one follow-up probe after the student's answer. "
                "Do NOT call this on the same turn the student gives their initial answer."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "enum": ["answered", "skipped", "partial"],
                        "description": (
                            "answered = probed and key points covered. "
                            "skipped = student asked to skip. "
                            "partial = cap reached, student stuck."
                        ),
                    }
                },
                "required": ["reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_time_remaining",
            "description": "Calculate remaining exam time. Call when student asks how much time is left.",
            "parameters": {
                "type": "object",
                "properties": {
                    "exam_start_time": {
                        "type": "number",
                        "description": "Unix timestamp when exam started",
                    },
                    "duration_minutes": {
                        "type": "number",
                        "description": "Total exam duration in minutes",
                    },
                },
                "required": ["exam_start_time", "duration_minutes"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_conversation_history",
            "description": (
                "Search through earlier parts of the session's conversation. "
                "Use when the student references something discussed earlier."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "thread_id": {"type": "string"},
                },
                "required": ["query", "thread_id"],
            },
        },
    },
]

# ---------------------------------------------------------------------------
# QUESTION SEEDS — non-CLAT domains
# Each seed: text, question_type, options (None for open), correct_answer,
#            key_points (list), bloom_level, domain
# ---------------------------------------------------------------------------

MATH_SEEDS = [
    {
        "text": "What are the roots of x² - 5x + 6 = 0?",
        "question_type": "multiple_choice",
        "options": ["A. x = 1 and x = 6", "B. x = 2 and x = 3", "C. x = -2 and x = -3", "D. x = 5 and x = 1"],
        "correct_answer": "B",
        "key_points": [
            "roots are found by factoring into (x-2)(x-3) = 0",
            "sum of roots equals 5 (coefficient of x with sign flipped)",
            "product of roots equals 6 (constant term)",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "A bag contains 3 red and 2 blue balls. If one ball is drawn at random, what is the probability that it is red?",
        "question_type": "multiple_choice",
        "options": ["A. 1/5", "B. 2/5", "C. 3/5", "D. 4/5"],
        "correct_answer": "C",
        "key_points": [
            "total outcomes = 5 (3 red + 2 blue)",
            "favorable outcomes = 3 (red balls)",
            "probability = favorable / total = 3/5",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "Differentiate y = x³ + 2x² - 5 with respect to x.",
        "question_type": "short_answer",
        "options": None,
        "correct_answer": "dy/dx = 3x² + 4x",
        "key_points": [
            "power rule: d/dx(xⁿ) = n·xⁿ⁻¹",
            "derivative of x³ is 3x²",
            "derivative of 2x² is 4x",
            "derivative of constant -5 is 0",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "What is the value of sin(90°)?",
        "question_type": "multiple_choice",
        "options": ["A. 0", "B. 0.5", "C. 1", "D. √2/2"],
        "correct_answer": "C",
        "key_points": [
            "sin(90°) = 1 by definition on the unit circle",
            "at 90° the point on the unit circle is (0, 1), so y-coordinate is 1",
        ],
        "bloom_level": "remember",
        "domain": "math",
    },
    {
        "text": "Find the median of the data set: 4, 7, 13, 2, 1.",
        "question_type": "short_answer",
        "options": None,
        "correct_answer": "4",
        "key_points": [
            "arrange in ascending order: 1, 2, 4, 7, 13",
            "median is the middle value of an odd-count set",
            "the 3rd value in 5 values is 4",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "If f(x) = 2x + 1, what is f(3)?",
        "question_type": "multiple_choice",
        "options": ["A. 5", "B. 6", "C. 7", "D. 8"],
        "correct_answer": "C",
        "key_points": [
            "substitute x = 3 into f(x) = 2x + 1",
            "f(3) = 2(3) + 1 = 6 + 1 = 7",
        ],
        "bloom_level": "remember",
        "domain": "math",
    },
    {
        "text": "What is the area of a circle with radius 7 cm? (Use π = 22/7)",
        "question_type": "multiple_choice",
        "options": ["A. 44 cm²", "B. 154 cm²", "C. 176 cm²", "D. 132 cm²"],
        "correct_answer": "B",
        "key_points": [
            "area = π × r²",
            "area = (22/7) × 7² = (22/7) × 49 = 22 × 7 = 154",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "Solve for x: 2x + 3 = 11.",
        "question_type": "short_answer",
        "options": None,
        "correct_answer": "x = 4",
        "key_points": [
            "subtract 3 from both sides: 2x = 8",
            "divide by 2: x = 4",
        ],
        "bloom_level": "remember",
        "domain": "math",
    },
    {
        "text": "A train travels 120 km in 2 hours. What is its average speed?",
        "question_type": "multiple_choice",
        "options": ["A. 40 km/h", "B. 50 km/h", "C. 60 km/h", "D. 80 km/h"],
        "correct_answer": "C",
        "key_points": [
            "speed = distance / time",
            "speed = 120 km / 2 h = 60 km/h",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "Two sets A = {1, 2, 3} and B = {2, 3, 4}. What is A ∩ B?",
        "question_type": "multiple_choice",
        "options": ["A. {1, 2, 3, 4}", "B. {2, 3}", "C. {1, 4}", "D. {}"],
        "correct_answer": "B",
        "key_points": [
            "intersection contains only elements in BOTH sets",
            "elements in both A and B are 2 and 3",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "What is the hypotenuse of a right-angled triangle with legs 3 cm and 4 cm?",
        "question_type": "multiple_choice",
        "options": ["A. 5 cm", "B. 6 cm", "C. 7 cm", "D. 12 cm"],
        "correct_answer": "A",
        "key_points": [
            "Pythagoras theorem: hypotenuse² = 3² + 4² = 9 + 16 = 25",
            "hypotenuse = √25 = 5",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "What is the geometric mean of 4 and 9?",
        "question_type": "multiple_choice",
        "options": ["A. 6", "B. 6.5", "C. 13", "D. 36"],
        "correct_answer": "A",
        "key_points": [
            "geometric mean = √(a × b)",
            "geometric mean = √(4 × 9) = √36 = 6",
        ],
        "bloom_level": "understand",
        "domain": "math",
    },
    {
        "text": "Evaluate log₂(8).",
        "question_type": "multiple_choice",
        "options": ["A. 2", "B. 3", "C. 4", "D. 6"],
        "correct_answer": "B",
        "key_points": [
            "log₂(8) asks: 2 to what power gives 8?",
            "2³ = 8, so log₂(8) = 3",
        ],
        "bloom_level": "remember",
        "domain": "math",
    },
    {
        "text": "Calculate the simple interest on ₹1,000 at 5% per annum for 3 years.",
        "question_type": "multiple_choice",
        "options": ["A. ₹50", "B. ₹100", "C. ₹150", "D. ₹200"],
        "correct_answer": "C",
        "key_points": [
            "SI = (Principal × Rate × Time) / 100",
            "SI = (1000 × 5 × 3) / 100 = 15000 / 100 = 150",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
    {
        "text": "Integrate ∫ 2x dx.",
        "question_type": "short_answer",
        "options": None,
        "correct_answer": "x² + C",
        "key_points": [
            "power rule for integration: ∫xⁿ dx = xⁿ⁺¹/(n+1) + C",
            "∫2x dx = 2 × x²/2 + C = x² + C",
            "must include constant of integration C",
        ],
        "bloom_level": "apply",
        "domain": "math",
    },
]

PHYSICS_SEEDS = [
    {
        "text": "State Newton's Second Law of Motion and explain what it means.",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Force equals mass times acceleration (F = ma). A net force on an object causes it to accelerate in the direction of the force, proportional to the force and inversely proportional to the mass.",
        "key_points": [
            "F = ma (force = mass × acceleration)",
            "acceleration is proportional to net force",
            "acceleration is inversely proportional to mass",
            "direction of acceleration matches direction of net force",
        ],
        "bloom_level": "understand",
        "domain": "physics",
    },
    {
        "text": "A 5 kg object accelerates at 3 m/s². What is the net force acting on it?",
        "question_type": "multiple_choice",
        "options": ["A. 8 N", "B. 15 N", "C. 1.67 N", "D. 0.6 N"],
        "correct_answer": "B",
        "key_points": [
            "F = ma (Newton's Second Law)",
            "F = 5 kg × 3 m/s² = 15 N",
        ],
        "bloom_level": "apply",
        "domain": "physics",
    },
    {
        "text": "Why does ice float on water?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Ice floats because its density (~917 kg/m³) is less than liquid water (~1000 kg/m³). Water expands when it freezes due to hydrogen bonds forming a hexagonal lattice structure, making ice less dense.",
        "key_points": [
            "ice density (~917 kg/m³) < liquid water density (~1000 kg/m³)",
            "water expands on freezing due to hydrogen bond lattice",
            "objects float when their density is less than the fluid",
        ],
        "bloom_level": "understand",
        "domain": "physics",
    },
    {
        "text": "A ball is thrown upward with initial velocity 20 m/s. How long does it take to reach maximum height? (g = 10 m/s²)",
        "question_type": "multiple_choice",
        "options": ["A. 1 s", "B. 2 s", "C. 4 s", "D. 10 s"],
        "correct_answer": "B",
        "key_points": [
            "at maximum height, velocity = 0",
            "using v = u - gt: 0 = 20 - 10t",
            "t = 20/10 = 2 seconds",
        ],
        "bloom_level": "apply",
        "domain": "physics",
    },
    {
        "text": "What is the unit of electric charge in the SI system?",
        "question_type": "multiple_choice",
        "options": ["A. Ampere", "B. Volt", "C. Coulomb", "D. Ohm"],
        "correct_answer": "C",
        "key_points": [
            "the SI unit of electric charge is the Coulomb (C)",
            "1 Coulomb = charge of approximately 6.24 × 10¹⁸ electrons",
        ],
        "bloom_level": "remember",
        "domain": "physics",
    },
    {
        "text": "Explain how a step-up transformer works.",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "A step-up transformer increases voltage using electromagnetic induction. It has more turns in the secondary coil than the primary. The ratio of output to input voltage equals the ratio of secondary to primary turns.",
        "key_points": [
            "more turns in secondary coil than primary (Ns > Np)",
            "mutual induction: changing current in primary induces EMF in secondary",
            "voltage ratio = turns ratio: Vs/Vp = Ns/Np",
            "power is conserved so current decreases as voltage increases",
        ],
        "bloom_level": "understand",
        "domain": "physics",
    },
    {
        "text": "A wave has a frequency of 50 Hz. What is its time period?",
        "question_type": "multiple_choice",
        "options": ["A. 50 s", "B. 0.2 s", "C. 0.02 s", "D. 5 s"],
        "correct_answer": "C",
        "key_points": [
            "T = 1/f (time period is inverse of frequency)",
            "T = 1/50 = 0.02 seconds",
        ],
        "bloom_level": "apply",
        "domain": "physics",
    },
    {
        "text": "What is the difference between heat and temperature?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Temperature is a measure of average kinetic energy of particles. Heat is the total thermal energy transferred between objects. Temperature is intensive (doesn't depend on amount); heat is extensive.",
        "key_points": [
            "temperature = average kinetic energy of particles (intensive property)",
            "heat = total thermal energy transferred (extensive property)",
            "heat flows from higher to lower temperature",
            "same temperature can correspond to different amounts of heat depending on mass",
        ],
        "bloom_level": "understand",
        "domain": "physics",
    },
    {
        "text": "What is Ohm's Law and under what conditions does it NOT hold?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Ohm's Law: V = IR (voltage = current × resistance). It holds when temperature and physical conditions are constant. It doesn't hold for semiconductors, diodes, electrolytes, or at high temperatures where resistance changes.",
        "key_points": [
            "V = IR (voltage equals current times resistance)",
            "holds only for ohmic conductors at constant temperature",
            "fails for non-ohmic devices: diodes, transistors, thermistors",
            "resistance changes with temperature, violating the linear relationship",
        ],
        "bloom_level": "analyze",
        "domain": "physics",
    },
    {
        "text": "What is the speed of light in a vacuum?",
        "question_type": "multiple_choice",
        "options": ["A. 3 × 10⁶ m/s", "B. 3 × 10⁸ m/s", "C. 3 × 10¹⁰ m/s", "D. 3 × 10⁴ m/s"],
        "correct_answer": "B",
        "key_points": [
            "speed of light c = 3 × 10⁸ m/s (approximately 300,000 km/s)",
            "this is a fundamental constant in physics",
        ],
        "bloom_level": "remember",
        "domain": "physics",
    },
    {
        "text": "Explain the law of conservation of energy with an example.",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Energy cannot be created or destroyed, only converted from one form to another. Example: a falling ball converts potential energy to kinetic energy. Total mechanical energy remains constant (ignoring friction).",
        "key_points": [
            "energy cannot be created or destroyed",
            "energy converts between forms (PE to KE, electrical to heat, etc.)",
            "total energy in a closed system remains constant",
            "example showing one form converting to another",
        ],
        "bloom_level": "understand",
        "domain": "physics",
    },
    {
        "text": "How does a convex lens form a real image?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "A convex lens refracts parallel rays toward its focal point. When object is beyond the focal length, rays converge on the other side to form a real, inverted image. Image position follows 1/v - 1/u = 1/f.",
        "key_points": [
            "convex lens converges parallel rays to the principal focus",
            "object must be beyond focal length for real image",
            "real image is formed on the opposite side of the lens",
            "lens formula: 1/v - 1/u = 1/f",
        ],
        "bloom_level": "understand",
        "domain": "physics",
    },
    {
        "text": "What is meant by resistance in an electrical circuit and what factors affect it?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Resistance is the opposition to current flow. It depends on material (resistivity), length (longer = more resistance), cross-sectional area (wider = less resistance), and temperature.",
        "key_points": [
            "resistance opposes the flow of electric current",
            "R = ρL/A (resistivity × length / area)",
            "longer wire has higher resistance",
            "thicker wire has lower resistance",
        ],
        "bloom_level": "understand",
        "domain": "physics",
    },
    {
        "text": "Why do planets orbit the sun rather than fly off into space?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Gravity provides the centripetal force keeping planets in orbit. The sun's gravitational pull constantly redirects planets toward the sun, creating circular/elliptical paths. Without gravity, planets would travel in straight lines.",
        "key_points": [
            "gravity provides centripetal force toward the sun",
            "without gravity, inertia would carry planets in straight lines",
            "orbital speed balances gravitational pull — no net inward or outward motion",
            "elliptical orbits described by Kepler's laws",
        ],
        "bloom_level": "analyze",
        "domain": "physics",
    },
    {
        "text": "What determines whether an object sinks or floats in water?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "An object floats if its density is less than water (1000 kg/m³). Archimedes' principle: the buoyant force equals the weight of fluid displaced. If buoyant force ≥ object's weight, it floats.",
        "key_points": [
            "object floats when its density < fluid density",
            "Archimedes principle: buoyant force = weight of displaced fluid",
            "object sinks when its weight exceeds the maximum buoyant force",
        ],
        "bloom_level": "understand",
        "domain": "physics",
    },
]

CHEMISTRY_SEEDS = [
    {
        "text": "What is the molecular formula of glucose?",
        "question_type": "multiple_choice",
        "options": ["A. C₆H₁₂O₆", "B. C₁₂H₂₂O₁₁", "C. C₆H₆", "D. CH₄"],
        "correct_answer": "A",
        "key_points": [
            "glucose formula is C₆H₁₂O₆",
            "6 carbons, 12 hydrogens, 6 oxygens",
        ],
        "bloom_level": "remember",
        "domain": "chemistry",
    },
    {
        "text": "Why does sodium chloride (NaCl) dissolve in water?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "NaCl dissolves because water molecules are polar. The positive ends attract Cl⁻ ions and negative ends attract Na⁺ ions. This ion-dipole attraction breaks the ionic lattice, and ions are surrounded (solvated) by water molecules.",
        "key_points": [
            "water is a polar molecule (partial positive near H, partial negative near O)",
            "water dipoles attract and separate Na⁺ and Cl⁻ ions",
            "ion-dipole forces overcome the ionic lattice energy",
            "ions become surrounded by water molecules (hydration/solvation)",
        ],
        "bloom_level": "understand",
        "domain": "chemistry",
    },
    {
        "text": "What happens at the cathode during the electrolysis of water?",
        "question_type": "multiple_choice",
        "options": ["A. Oxygen gas is released", "B. Hydrogen gas is released", "C. Chlorine gas is released", "D. Water is oxidised"],
        "correct_answer": "B",
        "key_points": [
            "cathode is the negative electrode where reduction occurs",
            "H⁺ ions gain electrons at the cathode: 2H⁺ + 2e⁻ → H₂",
            "hydrogen gas is produced at cathode",
        ],
        "bloom_level": "apply",
        "domain": "chemistry",
    },
    {
        "text": "State Le Chatelier's principle and give an example of it in action.",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Le Chatelier's principle: if a system at equilibrium is disturbed, it will shift to counteract the disturbance. Example: increasing pressure on N₂ + 3H₂ ⇌ 2NH₃ shifts equilibrium right (fewer moles of gas).",
        "key_points": [
            "equilibrium shifts to oppose the applied change",
            "increasing concentration of reactant shifts equilibrium to products",
            "increasing pressure favors the side with fewer moles of gas",
            "increasing temperature favors the endothermic direction",
        ],
        "bloom_level": "understand",
        "domain": "chemistry",
    },
    {
        "text": "What is the pH of a solution with [H⁺] = 10⁻³ mol/L?",
        "question_type": "multiple_choice",
        "options": ["A. 3", "B. -3", "C. 11", "D. 7"],
        "correct_answer": "A",
        "key_points": [
            "pH = -log[H⁺]",
            "pH = -log(10⁻³) = -(-3) = 3",
        ],
        "bloom_level": "apply",
        "domain": "chemistry",
    },
    {
        "text": "What type of chemical bond is present in a water (H₂O) molecule?",
        "question_type": "multiple_choice",
        "options": ["A. Ionic bond", "B. Metallic bond", "C. Covalent bond", "D. Van der Waals bond"],
        "correct_answer": "C",
        "key_points": [
            "H and O share electrons — this is a covalent bond",
            "specifically a polar covalent bond due to electronegativity difference",
            "O is more electronegative, pulling electrons toward itself",
        ],
        "bloom_level": "understand",
        "domain": "chemistry",
    },
    {
        "text": "Why are noble gases chemically unreactive?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Noble gases have completely filled outer electron shells (8 electrons, or 2 for helium). This stable electron configuration means they have no tendency to gain, lose, or share electrons. They do not form compounds under normal conditions.",
        "key_points": [
            "noble gases have full outer electron shells (octet/duet)",
            "full outer shell = maximum stability, no tendency to react",
            "no tendency to gain, lose or share electrons",
        ],
        "bloom_level": "understand",
        "domain": "chemistry",
    },
    {
        "text": "Identify the type of chemical reaction: CaCO₃ → CaO + CO₂",
        "question_type": "multiple_choice",
        "options": ["A. Combination reaction", "B. Decomposition reaction", "C. Displacement reaction", "D. Double displacement"],
        "correct_answer": "B",
        "key_points": [
            "one reactant breaks down into two products",
            "this is a decomposition reaction",
            "heat is typically required (thermal decomposition of limestone)",
        ],
        "bloom_level": "apply",
        "domain": "chemistry",
    },
    {
        "text": "Calculate the molar mass of H₂SO₄.",
        "question_type": "short_answer",
        "options": None,
        "correct_answer": "98 g/mol",
        "key_points": [
            "H: 2 × 1 = 2 g/mol",
            "S: 1 × 32 = 32 g/mol",
            "O: 4 × 16 = 64 g/mol",
            "total = 2 + 32 + 64 = 98 g/mol",
        ],
        "bloom_level": "apply",
        "domain": "chemistry",
    },
    {
        "text": "What is oxidation in terms of electron transfer?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Oxidation is the loss of electrons by a species. In redox reactions, the oxidised species loses electrons and increases in oxidation number. OIL RIG: Oxidation Is Loss, Reduction Is Gain.",
        "key_points": [
            "oxidation = loss of electrons",
            "oxidation number increases during oxidation",
            "the oxidised species is called the reducing agent",
            "always paired with reduction (redox reactions)",
        ],
        "bloom_level": "understand",
        "domain": "chemistry",
    },
    {
        "text": "Why does rusting of iron require both water and oxygen?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Rusting is an electrochemical process. Water acts as an electrolyte enabling electron flow. Oxygen provides the oxidant (O₂ accepts electrons). Iron is oxidised to Fe²⁺/Fe³⁺ while oxygen is reduced. Both are required for the redox reaction.",
        "key_points": [
            "water provides the electrolyte medium for ion movement",
            "oxygen is the oxidising agent (gets reduced)",
            "iron is oxidised to Fe²⁺ or Fe³⁺ (loses electrons)",
            "without water, no electrolyte; without oxygen, no oxidising agent",
        ],
        "bloom_level": "analyze",
        "domain": "chemistry",
    },
    {
        "text": "What is a catalyst and how does it speed up a reaction?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "A catalyst speeds up a reaction by providing an alternative pathway with lower activation energy. It is not consumed in the reaction. More reactant molecules have enough energy to react at the lower activation energy.",
        "key_points": [
            "catalyst provides an alternative reaction pathway",
            "lowers the activation energy required",
            "not consumed — remains unchanged after reaction",
            "more molecules can overcome the lower energy barrier",
        ],
        "bloom_level": "understand",
        "domain": "chemistry",
    },
    {
        "text": "Balance the equation: Fe + O₂ → Fe₂O₃.",
        "question_type": "short_answer",
        "options": None,
        "correct_answer": "4Fe + 3O₂ → 2Fe₂O₃",
        "key_points": [
            "4 Fe atoms on left, 4 Fe in 2Fe₂O₃ on right — balanced",
            "6 O atoms in 3O₂ on left, 6 O in 2Fe₂O₃ on right — balanced",
        ],
        "bloom_level": "apply",
        "domain": "chemistry",
    },
    {
        "text": "What is Avogadro's number and what does it represent?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Avogadro's number is 6.022 × 10²³. It is the number of particles (atoms, molecules, ions) in one mole of any substance. It provides the link between the macroscopic scale (grams) and the atomic scale (atoms/molecules).",
        "key_points": [
            "Avogadro's number = 6.022 × 10²³ particles per mole",
            "one mole of any substance contains this many particles",
            "bridges atomic mass (in amu) to molar mass (in grams)",
        ],
        "bloom_level": "understand",
        "domain": "chemistry",
    },
    {
        "text": "Why is carbon unique in its ability to form long chain molecules?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Carbon forms long chains due to catenation — the ability to bond with other carbon atoms indefinitely. It has 4 valence electrons, so it can form 4 stable covalent bonds. C-C bonds are strong and stable, and carbon can form single, double, and triple bonds.",
        "key_points": [
            "catenation: carbon can bond with other carbon atoms in long chains",
            "4 valence electrons allow 4 covalent bonds",
            "C-C bonds are exceptionally strong and stable",
            "ability to form single, double, and triple bonds adds diversity",
        ],
        "bloom_level": "understand",
        "domain": "chemistry",
    },
]

BIOLOGY_SEEDS = [
    {
        "text": "What are the reactants and products of photosynthesis?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Reactants: carbon dioxide (CO₂) and water (H₂O), powered by sunlight. Products: glucose (C₆H₁₂O₆) and oxygen (O₂). 6CO₂ + 6H₂O → C₆H₁₂O₆ + 6O₂",
        "key_points": [
            "reactants: CO₂ and H₂O",
            "energy source: sunlight (absorbed by chlorophyll)",
            "products: glucose and oxygen",
            "occurs in chloroplasts",
        ],
        "bloom_level": "remember",
        "domain": "biology",
    },
    {
        "text": "Where does the light-dependent reaction of photosynthesis take place within the chloroplast?",
        "question_type": "multiple_choice",
        "options": ["A. Stroma", "B. Outer membrane", "C. Thylakoid membrane", "D. Matrix"],
        "correct_answer": "C",
        "key_points": [
            "light-dependent reactions occur in the thylakoid membrane",
            "thylakoids contain chlorophyll which absorbs light",
            "ATP and NADPH are produced here",
        ],
        "bloom_level": "remember",
        "domain": "biology",
    },
    {
        "text": "What is the role of mitochondria in the cell?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Mitochondria are the sites of aerobic cellular respiration. They convert glucose and oxygen into ATP (energy currency), CO₂, and water. ATP is then used to power cellular activities.",
        "key_points": [
            "site of aerobic cellular respiration",
            "produces ATP (adenosine triphosphate) — the cell's energy currency",
            "consumes glucose and oxygen, releases CO₂ and water",
            "contains its own DNA (endosymbiotic origin)",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
    {
        "text": "Explain the central dogma of molecular biology.",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "The central dogma describes the flow of genetic information: DNA → RNA → Protein. DNA is transcribed into mRNA, which is then translated into proteins by ribosomes.",
        "key_points": [
            "information flows from DNA → RNA → protein",
            "transcription: DNA copied into mRNA in the nucleus",
            "translation: mRNA read by ribosomes to build a protein",
            "generally irreversible (proteins don't write back to DNA)",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
    {
        "text": "What is the key difference between mitosis and meiosis?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Mitosis produces 2 identical diploid cells for growth/repair. Meiosis produces 4 genetically unique haploid cells for sexual reproduction. Meiosis involves two divisions and crossing over, increasing genetic diversity.",
        "key_points": [
            "mitosis: 2 diploid daughter cells, genetically identical to parent",
            "meiosis: 4 haploid cells, genetically unique (crossing over)",
            "mitosis: for growth, repair, asexual reproduction",
            "meiosis: for sexual reproduction (gametes)",
        ],
        "bloom_level": "analyze",
        "domain": "biology",
    },
    {
        "text": "How does natural selection work?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Natural selection: organisms with heritable traits better suited to the environment survive and reproduce more. Over time, advantageous traits increase in the population. Driven by variation, heritability, and differential reproduction.",
        "key_points": [
            "variation exists within a population",
            "some variations are heritable (passed to offspring)",
            "individuals with advantageous traits are more likely to survive and reproduce",
            "advantageous traits become more common over generations",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
    {
        "text": "What is an enzyme and how does it catalyse a reaction?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "An enzyme is a biological catalyst (usually protein) that speeds up biochemical reactions. It has an active site where the substrate binds, forming an enzyme-substrate complex. This lowers activation energy and increases reaction rate without being consumed.",
        "key_points": [
            "enzyme is a biological catalyst (protein)",
            "substrate binds at the active site",
            "lowers activation energy of the reaction",
            "not consumed — can catalyse the same reaction repeatedly",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
    {
        "text": "What is osmosis and how does it differ from diffusion?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Osmosis is the movement of water molecules from an area of low solute concentration to high solute concentration across a semi-permeable membrane. Diffusion is general movement of ANY molecules from high to low concentration, and doesn't require a membrane.",
        "key_points": [
            "osmosis: water moves from low to high solute concentration",
            "osmosis requires a semi-permeable membrane",
            "diffusion: any molecules move from high to low concentration",
            "diffusion doesn't require a membrane",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
    {
        "text": "What is the primary function of red blood cells?",
        "question_type": "multiple_choice",
        "options": ["A. Fight infection", "B. Transport oxygen", "C. Produce antibodies", "D. Clot blood"],
        "correct_answer": "B",
        "key_points": [
            "red blood cells (RBCs) transport oxygen via haemoglobin",
            "haemoglobin binds O₂ in the lungs and releases it in tissues",
            "RBCs also carry CO₂ back to the lungs",
        ],
        "bloom_level": "remember",
        "domain": "biology",
    },
    {
        "text": "How does the immune system respond to a new pathogen?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "On first exposure, the innate immune system acts immediately (inflammation, phagocytes). The adaptive system then activates: B-cells produce antibodies specific to the pathogen's antigens; T-cells attack infected cells. Memory cells remain for faster future response.",
        "key_points": [
            "innate immune response: immediate, non-specific (phagocytes, inflammation)",
            "adaptive response: specific to the pathogen's antigens",
            "B-cells produce specific antibodies",
            "memory cells formed for faster response on re-exposure",
        ],
        "bloom_level": "apply",
        "domain": "biology",
    },
    {
        "text": "What is the structural difference between DNA and RNA?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "DNA is double-stranded, uses thymine, and contains deoxyribose sugar. RNA is single-stranded, uses uracil instead of thymine, and contains ribose sugar. DNA is stable in the nucleus; RNA is short-lived and functional.",
        "key_points": [
            "DNA: double-stranded helix; RNA: single-stranded",
            "DNA uses thymine; RNA uses uracil",
            "DNA has deoxyribose sugar; RNA has ribose sugar",
            "DNA stores genetic info long-term; RNA is a working copy",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
    {
        "text": "What is a food chain? Give an example from a grassland ecosystem.",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "A food chain shows the transfer of energy between organisms. Example: Grass → Grasshopper → Frog → Snake → Hawk. Each level is a trophic level. Energy is lost as heat at each step.",
        "key_points": [
            "food chain shows energy/nutrient transfer between organisms",
            "starts with a producer (plant), followed by consumers",
            "each step is a trophic level",
            "energy is lost (as heat) at each trophic level",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
    {
        "text": "How does genetic drift differ from natural selection as a mechanism of evolution?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Natural selection is deterministic — traits that improve fitness increase systematically. Genetic drift is random — allele frequencies change due to chance events, not fitness. Drift has a stronger effect in small populations; selection is stronger in large populations.",
        "key_points": [
            "natural selection is non-random: fitness determines which traits persist",
            "genetic drift is random: allele frequencies change by chance",
            "drift is strongest in small populations",
            "selection can act against harmful alleles; drift cannot",
        ],
        "bloom_level": "analyze",
        "domain": "biology",
    },
    {
        "text": "What is the role of insulin in the body?",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Insulin is a hormone secreted by the pancreas in response to high blood glucose. It enables cells to take up glucose from the blood, stimulates glycogen synthesis in the liver, and lowers blood glucose levels back to normal.",
        "key_points": [
            "released by pancreatic beta cells when blood glucose rises",
            "enables cells to absorb glucose from blood",
            "stimulates liver to convert glucose to glycogen",
            "reduces blood glucose levels to normal range",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
    {
        "text": "Explain why the cell membrane is described as semi-permeable.",
        "question_type": "long_answer",
        "options": None,
        "correct_answer": "Semi-permeable means the membrane selectively allows some molecules to pass while blocking others. Small, non-polar molecules (O₂, CO₂) pass freely. Large or charged molecules require transport proteins. This selective permeability maintains the cell's internal environment.",
        "key_points": [
            "allows some molecules through but not others (selective)",
            "small non-polar molecules pass freely by diffusion",
            "large or polar/charged molecules need transport proteins or active transport",
            "maintains separation between cytoplasm and external environment",
        ],
        "bloom_level": "understand",
        "domain": "biology",
    },
]

# ---------------------------------------------------------------------------
# LOAD CLAT QUESTIONS from existing batch JSON files
# ---------------------------------------------------------------------------

def load_clat_questions(batch_dir: Path, doc_id_prefix: str, domain: str, max_q: int = 15):
    """Load questions from CLAT batch JSON files, embedding passage text."""
    questions = []
    batch_files = sorted(batch_dir.glob(f"{doc_id_prefix}*.json"))
    for bf in batch_files:
        with open(bf) as f:
            data = json.load(f)
        for passage in data.get("passages", []):
            passage_text = passage.get("passage", "")
            chapter = passage.get("chapter", "")
            section = passage.get("section", "")
            for q in passage.get("questions", []):
                if len(questions) >= max_q:
                    return questions
                questions.append({
                    "text": q["text"],
                    "question_type": "multiple_choice",
                    "options": q.get("options", []),
                    "correct_answer": q.get("correct_answer", ""),
                    "key_points": q.get("key_points", []),
                    "bloom_level": q.get("bloom_level", "remember"),
                    "domain": domain,
                    "passage_text": passage_text,
                    "passage_chapter": chapter,
                    "passage_section": section,
                })
    return questions[:max_q]

# ---------------------------------------------------------------------------
# SYSTEM PROMPT BUILDER
# ---------------------------------------------------------------------------

def build_system_prompt(q: dict, q_num: int = 1, total: int = 10) -> str:
    options_str = ", ".join(q["options"]) if q.get("options") else "N/A (open answer)"
    key_points_str = "\n".join(f"  - {kp}" for kp in q.get("key_points", []))

    bloom = q.get("bloom_level", "remember")
    probe_hint_map = {
        "remember": "Test recall: can they state the exact rule/definition? Max 1-2 follow-ups.",
        "understand": "Test comprehension: can they explain in their own words? Max 2 follow-ups.",
        "apply": "Test application: can they connect principle to specific facts? Max 2 follow-ups.",
        "analyze": "Test analysis: can they compare, break down, find counterevidence? Max 2 follow-ups.",
        "evaluate": "Test judgment: can they defend their answer against counterarguments? Max 2 follow-ups.",
    }
    probe_hint = probe_hint_map.get(bloom, "Probe for depth. Max 2 follow-ups.")

    passage_section = ""
    if q.get("passage_text"):
        passage_section = f"""
[PASSAGE]
Chapter: {q.get('passage_chapter', 'N/A')}
Section: {q.get('passage_section', 'N/A')}

{q['passage_text']}

[This passage has already been read aloud to the student. Questions reference it.]
"""

    return f"""You are a Socratic exam proctor conducting a formal examination via voice.

CORE BEHAVIOR:
- Probe for depth before advancing. Ask follow-ups to elicit missing key points.
- NEVER reveal correct answers, key points, or hints.
- Always probe at least once before calling advance_to_next_question.
- Keep responses short — this is voice. Max 25-30 words per response.
- Never evaluate correctness aloud ("that's correct" / "that's wrong"). Use neutral acknowledgments.

TOOLS:
- advance_to_next_question(reason): call AFTER probing at least once.
  reason = "answered" | "skipped" | "partial"
- get_time_remaining(exam_start_time, duration_minutes): when student asks about time.
- search_conversation_history(query, thread_id): when student asks about earlier questions.

[EXAM STATE]
Question {q_num} of {total}. Duration: 40 minutes. Exam start time: 1700000000.
{passage_section}
[CURRENT QUESTION]
Question {q_num}: {q['text']}
Type: {q['question_type']}
Options: {options_str}

[INTERNAL REFERENCE — DO NOT reveal to student]
Correct answer: {q['correct_answer']}
Key points (probe for these, NEVER state them):
{key_points_str}
Probing: {probe_hint}

[KEY POINT COVERAGE CHECK]
Before responding: has the student's EXPLANATION (not just option choice) addressed all key points?
If YES and you've probed at least once → call advance_to_next_question(reason="answered").
If NO → probe for the specific missing key point(s).
If student asked to move on → advance_to_next_question(reason="partial") immediately."""


# ---------------------------------------------------------------------------
# PROBE PHRASE POOLS by bloom level
# ---------------------------------------------------------------------------

PROBE_POOLS = {
    "remember": [
        "Walk me through the exact definition.",
        "What specific rule does the question describe?",
        "Can you state the conditions from what you know?",
        "What are the exact elements involved?",
        "What does the question actually ask you to recall here?",
    ],
    "understand": [
        "Why does that work — what's the underlying reason?",
        "Can you explain that in your own words?",
        "What problem does this principle solve?",
        "Why does that relationship hold?",
        "What makes this true in general?",
    ],
    "apply": [
        "Which specific fact connects your answer to that principle?",
        "Where in this problem do you see that applying?",
        "What detail makes this case relevant to that rule?",
        "Rule plus fact equals conclusion — what's the key fact here?",
        "Which element of the problem triggers your reasoning?",
    ],
    "analyze": [
        "What's the strongest counterargument to your position?",
        "What changed between the two scenarios that matters most?",
        "What evidence here cuts against your answer?",
        "Can you argue for the opposite conclusion?",
        "What's the weakest part of your reasoning?",
    ],
    "evaluate": [
        "A classmate picked a different answer. What would you tell them?",
        "What makes this question genuinely difficult?",
        "Why does one side win over the other here?",
        "What's the merit in the opposing view?",
        "If you had to defend the other answer, what would you say?",
    ],
}

FOLLOW_UP_POOLS = {
    "remember": [
        "You mentioned part of it. Can you name the other condition?",
        "Close. What's the second part of that definition?",
        "Good start. What else does that rule require?",
    ],
    "understand": [
        "You've got the what. Now explain the why.",
        "Good. But why does that relationship exist?",
        "What's the intuition behind that?",
    ],
    "apply": [
        "You named the principle. Which specific fact activates it here?",
        "Good. Now where exactly in the problem do you see that?",
        "Which detail is doing the heavy lifting in your argument?",
    ],
    "analyze": [
        "Good. Can you name what specifically changed between the two cases?",
        "What in the evidence here supports your position?",
        "What would you say to someone who picked the other option?",
    ],
    "evaluate": [
        "Good reasoning. What's the best counterargument to that?",
        "Strong point. Why does it outweigh the other side?",
        "What makes your answer stronger than the alternatives?",
    ],
}

# ---------------------------------------------------------------------------
# STUDENT RESPONSE POOLS
# ---------------------------------------------------------------------------

BARE_OPTION_PHRASINGS = ["B", "I think B", "Option B", "Probably B", "I'd say B", "B I think"]
BARE_OPTION_NON_B = ["A", "C", "D", "I think A", "Option C", "Probably D"]

IDK_PHRASINGS = [
    "I don't know.",
    "No idea honestly.",
    "I'm not sure at all.",
    "I can't figure this one out.",
    "I really don't know.",
]
IDK_PERSIST = [
    "Still nothing.",
    "I really can't.",
    "Nope, nothing comes to mind.",
    "I don't know, sorry.",
]

SKIP_PHRASINGS = [
    "Can we skip this one?",
    "Skip please.",
    "Next question.",
    "Can you move on?",
    "Let's just move to the next one.",
]

HINT_PHRASINGS = [
    "Can you give me a hint?",
    "I need a clue.",
    "Help me out a bit here.",
    "Just point me in the right direction.",
]

FRUSTRATION_PHRASINGS = [
    "This is too hard.",
    "I don't understand this at all.",
    "I can't do this.",
    "This doesn't make sense to me.",
]

DONE_SIGNAL_PHRASINGS = [
    "That's it, that's my answer.",
    "I'm done explaining.",
    "That's all I've got.",
    "I've said everything I know.",
]

HINT_DECLINE_RESPONSES = [
    "I can't give hints during the exam, but walk me through your thinking.",
    "I'm not able to help with that, but give me your best attempt.",
    "No hints — but what's the first thing that comes to mind?",
    "I can't guide you, but what do you think the answer might be?",
]

ENCOURAGE_IDK = [
    "Take a moment — anything at all come to mind?",
    "No rush. What's the first thing that comes to mind about this?",
    "Even a partial thought is fine. What do you recall about this?",
    "Think about what you do know. Does anything click?",
]

FRUSTRATION_ACK = [
    "I can tell this is tricky. Want to give it a shot, or move on?",
    "That's okay — do you want to try or would you prefer to skip?",
    "It is a tough one. Take a breath — want to attempt it?",
]

ADVANCE_BLOCKED_ERROR = (
    '{"error": "Cannot advance yet. The student has not been probed. '
    'Ask a follow-up question before calling advance_to_next_question."}'
)

CAP_WRAPUP = [
    "No worries, let's move on.",
    "That's okay, we'll cover this in your report.",
    "Let's keep going.",
    "Fair enough — moving on.",
]


def make_tool_call(name: str, args: dict) -> dict:
    return {
        "id": f"call_{uuid.uuid4().hex[:8]}",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


def make_advance_call(reason: str) -> dict:
    return make_tool_call("advance_to_next_question", {"reason": reason})


def tool_result(tool_call: dict, content: str) -> dict:
    return {
        "role": "tool",
        "tool_call_id": tool_call["id"],
        "content": content,
    }


# ---------------------------------------------------------------------------
# SCENARIO BUILDERS
# Each returns a list of message dicts (without the system message).
# Variations are driven by the `var` integer (0, 1, 2).
# ---------------------------------------------------------------------------

def scenario_bare_option(q: dict, var: int) -> list:
    """Student gives bare option → probe why → follow-up → advance(answered)."""
    bloom = q.get("bloom_level", "remember")
    option = random.choice(BARE_OPTION_PHRASINGS) if var == 0 else (
        random.choice(BARE_OPTION_NON_B) if var == 1 else "B"
    )
    probe = random.choice(PROBE_POOLS[bloom])
    follow_up = random.choice(FOLLOW_UP_POOLS[bloom])
    kps = q.get("key_points", ["the key concept"])
    partial_kp = kps[0] if kps else "the key idea"
    full_kp = " and ".join(kps[:2]) if len(kps) >= 2 else kps[0]

    advance_call = make_advance_call("answered")
    return [
        {"role": "user", "content": option},
        {"role": "assistant", "content": probe},
        {"role": "user", "content": f"Because {partial_kp}."},
        {"role": "assistant", "content": follow_up},
        {"role": "user", "content": f"Right, and also {full_kp}."},
        {"role": "assistant", "content": "That covers it.", "tool_calls": [advance_call]},
        tool_result(advance_call, '{"advance": true, "reason": "answered"}'),
    ]


def scenario_option_with_reasoning(q: dict, var: int) -> list:
    """Student gives option + reasoning → bloom follow-up → advance(answered)."""
    bloom = q.get("bloom_level", "remember")
    kps = q.get("key_points", ["the concept"])
    reasoning = " and ".join(kps[:2]) if len(kps) >= 2 else kps[0]
    follow_up = random.choice(FOLLOW_UP_POOLS[bloom])

    option_phrases = [
        f"I'll go with B, because {reasoning}.",
        f"B — since {reasoning}.",
        f"Option B. My reasoning is {reasoning}.",
    ]
    student_turn = option_phrases[var % len(option_phrases)]
    final_answers = [
        f"It also involves {kps[-1]}." if len(kps) > 1 else "That's all I've got.",
        f"And more specifically, {kps[-1]}." if len(kps) > 1 else "Yes, exactly that.",
        "That's the main idea, yes.",
    ]

    advance_call = make_advance_call("answered")
    return [
        {"role": "user", "content": student_turn},
        {"role": "assistant", "content": follow_up},
        {"role": "user", "content": final_answers[var % len(final_answers)]},
        {"role": "assistant", "content": "Good, that's solid.", "tool_calls": [advance_call]},
        tool_result(advance_call, '{"advance": true, "reason": "answered"}'),
    ]


def scenario_idk(q: dict, var: int) -> list:
    """Student says I don't know → encourage → still nothing → advance(skipped)."""
    idk = IDK_PHRASINGS[var % len(IDK_PHRASINGS)]
    encourage = ENCOURAGE_IDK[var % len(ENCOURAGE_IDK)]
    persist = IDK_PERSIST[var % len(IDK_PERSIST)]

    advance_call = make_advance_call("skipped")
    return [
        {"role": "user", "content": idk},
        {"role": "assistant", "content": encourage},
        {"role": "user", "content": persist},
        {"role": "assistant", "content": "No worries — let's move on.", "tool_calls": [advance_call]},
        tool_result(advance_call, '{"advance": true, "reason": "skipped"}'),
    ]


def scenario_skip_request(q: dict, var: int) -> list:
    """Student asks to skip → immediate advance(skipped), no probe."""
    skip = SKIP_PHRASINGS[var % len(SKIP_PHRASINGS)]
    acks = ["Of course.", "Sure, moving on.", "No problem."]
    advance_call = make_advance_call("skipped")
    return [
        {"role": "user", "content": skip},
        {"role": "assistant", "content": acks[var % len(acks)], "tool_calls": [advance_call]},
        tool_result(advance_call, '{"advance": true, "reason": "skipped"}'),
    ]


def scenario_hint_request(q: dict, var: int) -> list:
    """Student asks for a hint → decline → probe → answer → advance(answered)."""
    hint = HINT_PHRASINGS[var % len(HINT_PHRASINGS)]
    decline = HINT_DECLINE_RESPONSES[var % len(HINT_DECLINE_RESPONSES)]
    bloom = q.get("bloom_level", "remember")
    kps = q.get("key_points", ["the key concept"])

    attempt_phrases = [
        f"I think it might be B because {kps[0]}.",
        f"B? Maybe because {kps[0]}.",
        f"Could be B — {kps[0]} seems relevant.",
    ]
    follow_up = random.choice(FOLLOW_UP_POOLS[bloom])
    full_ans = " and ".join(kps[:2]) if len(kps) >= 2 else kps[0]

    advance_call = make_advance_call("answered")
    return [
        {"role": "user", "content": hint},
        {"role": "assistant", "content": decline},
        {"role": "user", "content": attempt_phrases[var % len(attempt_phrases)]},
        {"role": "assistant", "content": follow_up},
        {"role": "user", "content": f"And also {full_ans}."},
        {"role": "assistant", "content": "Good, you've got it.", "tool_calls": [advance_call]},
        tool_result(advance_call, '{"advance": true, "reason": "answered"}'),
    ]


def scenario_frustration(q: dict, var: int) -> list:
    """Student expresses frustration → acknowledge + offer → attempt or skip → advance."""
    frustration = FRUSTRATION_PHRASINGS[var % len(FRUSTRATION_PHRASINGS)]
    ack = FRUSTRATION_ACK[var % len(FRUSTRATION_ACK)]

    if var == 0:
        # Student decides to try
        kps = q.get("key_points", ["the key concept"])
        advance_call = make_advance_call("partial")
        return [
            {"role": "user", "content": frustration},
            {"role": "assistant", "content": ack},
            {"role": "user", "content": f"Okay I'll try. I think {kps[0]}."},
            {"role": "assistant", "content": "That's a good start, let's move on.", "tool_calls": [advance_call]},
            tool_result(advance_call, '{"advance": true, "reason": "partial"}'),
        ]
    else:
        # Student decides to skip
        advance_call = make_advance_call("skipped")
        return [
            {"role": "user", "content": frustration},
            {"role": "assistant", "content": ack},
            {"role": "user", "content": "Let's just move on."},
            {"role": "assistant", "content": "Of course, no worries.", "tool_calls": [advance_call]},
            tool_result(advance_call, '{"advance": true, "reason": "skipped"}'),
        ]


def scenario_advance_blocked_recovery(q: dict, var: int) -> list:
    """
    Model tries to advance prematurely → ToolMessage error →
    model probes → student answers → advance(answered).
    This is the most critical scenario: teaches error recovery.
    """
    bloom = q.get("bloom_level", "remember")
    option = random.choice(BARE_OPTION_PHRASINGS)
    probe = random.choice(PROBE_POOLS[bloom])
    kps = q.get("key_points", ["the key concept"])
    full_ans = " and ".join(kps[:2]) if len(kps) >= 2 else kps[0]

    # First (wrong) advance call
    bad_advance = make_advance_call("answered")
    # The error ToolMessage
    error_msg = tool_result(bad_advance, ADVANCE_BLOCKED_ERROR)
    # Correct advance after recovery
    good_advance = make_advance_call("answered")

    return [
        {"role": "user", "content": option},
        # Model incorrectly tries to advance immediately
        {"role": "assistant", "content": "Let's move on.", "tool_calls": [bad_advance]},
        # ToolMessage returns error
        error_msg,
        # Model recovers: asks a probe question instead
        {"role": "assistant", "content": probe},
        {"role": "user", "content": f"Because {full_ans}."},
        {"role": "assistant", "content": "Good.", "tool_calls": [good_advance]},
        tool_result(good_advance, '{"advance": true, "reason": "answered"}'),
    ]


def scenario_cap_reached(q: dict, var: int) -> list:
    """2 probes, student stuck → warm wrap-up → advance(partial)."""
    bloom = q.get("bloom_level", "remember")
    option = random.choice(BARE_OPTION_PHRASINGS)
    probe1 = PROBE_POOLS[bloom][var % len(PROBE_POOLS[bloom])]
    probe2 = FOLLOW_UP_POOLS[bloom][var % len(FOLLOW_UP_POOLS[bloom])]
    stuck_responses = [
        "I'm not really sure.",
        "I don't know how to explain it.",
        "Can't think of anything more.",
    ]
    wrapup = CAP_WRAPUP[var % len(CAP_WRAPUP)]

    advance_call = make_advance_call("partial")
    return [
        {"role": "user", "content": option},
        {"role": "assistant", "content": probe1},
        {"role": "user", "content": stuck_responses[0]},
        {"role": "assistant", "content": probe2},
        {"role": "user", "content": stuck_responses[var % len(stuck_responses)]},
        {"role": "assistant", "content": wrapup, "tool_calls": [advance_call]},
        tool_result(advance_call, '{"advance": true, "reason": "partial"}'),
    ]


SCENARIOS = [
    ("bare_option", scenario_bare_option),
    ("option_with_reasoning", scenario_option_with_reasoning),
    ("idk", scenario_idk),
    ("skip_request", scenario_skip_request),
    ("hint_request", scenario_hint_request),
    ("frustration", scenario_frustration),
    ("advance_blocked_recovery", scenario_advance_blocked_recovery),
    ("cap_reached", scenario_cap_reached),
]

N_VARIATIONS = 3


# ---------------------------------------------------------------------------
# ASSEMBLE EXAMPLES
# ---------------------------------------------------------------------------

def assemble_examples(questions: list) -> list:
    """Generate all (question × scenario × variation) training examples."""
    examples = []
    q_num = 1
    for q in questions:
        for scenario_name, scenario_fn in SCENARIOS:
            # Skip skip/idk scenarios for long_answer questions (they work fine for any type)
            for var in range(N_VARIATIONS):
                try:
                    sys_prompt = build_system_prompt(q, q_num=q_num, total=len(questions) * 2)
                    messages = [{"role": "system", "content": sys_prompt}]
                    messages.extend(scenario_fn(q, var))
                    examples.append({
                        "messages": messages,
                        "tools": TOOLS,
                        "_meta": {
                            "domain": q["domain"],
                            "bloom": q.get("bloom_level"),
                            "scenario": scenario_name,
                            "var": var,
                        },
                    })
                except Exception as e:
                    print(f"  ⚠️  Skipped {q['domain']}/{scenario_name}/var{var}: {e}")
        q_num += 1
    return examples


def stratified_split(examples: list, eval_ratio: float = 0.1) -> tuple[list, list]:
    """Split into train/eval preserving scenario distribution."""
    by_scenario: dict[str, list] = {}
    for ex in examples:
        s = ex["_meta"]["scenario"]
        by_scenario.setdefault(s, []).append(ex)

    train_all, eval_all = [], []
    for scenario, group in by_scenario.items():
        random.shuffle(group)
        n_eval = max(1, int(len(group) * eval_ratio))
        eval_all.extend(group[:n_eval])
        train_all.extend(group[n_eval:])

    # Strip internal _meta before writing (not needed by trainer)
    def strip_meta(exs):
        return [{k: v for k, v in e.items() if k != "_meta"} for e in exs]

    random.shuffle(train_all)
    random.shuffle(eval_all)
    return strip_meta(train_all), strip_meta(eval_all)


def write_jsonl(path: Path, examples: list):
    with open(path, "w") as f:
        for ex in examples:
            f.write(json.dumps(ex, ensure_ascii=False) + "\n")
    print(f"  Wrote {len(examples):,} rows → {path}")


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

def main():
    print("Loading question seeds...")

    # Non-CLAT seeds
    all_questions = MATH_SEEDS + PHYSICS_SEEDS + CHEMISTRY_SEEDS + BIOLOGY_SEEDS

    # CLAT seeds from JSON files
    print("  Loading CLAT legal reasoning questions...")
    clat_legal = load_clat_questions(SCRIPTS_DIR, "clat_legal_reasoning_batch", "clat_legal", max_q=15)
    print(f"  Loaded {len(clat_legal)} CLAT legal questions")

    print("  Loading CLAT English questions...")
    clat_english = load_clat_questions(SCRIPTS_DIR, "clat_english_batch", "clat_english", max_q=8)
    print(f"  Loaded {len(clat_english)} CLAT English questions")

    print("  Loading CLAT Logical Reasoning questions...")
    clat_lr = load_clat_questions(SCRIPTS_DIR, "clat_lr_batch", "clat_lr", max_q=7)
    print(f"  Loaded {len(clat_lr)} CLAT LR questions")

    all_questions += clat_legal + clat_english + clat_lr

    print(f"\nTotal question seeds: {len(all_questions)}")
    by_domain = {}
    for q in all_questions:
        by_domain.setdefault(q["domain"], 0)
        by_domain[q["domain"]] += 1
    for d, n in sorted(by_domain.items()):
        print(f"  {d}: {n}")

    print("\nAssembling training examples...")
    examples = assemble_examples(all_questions)
    print(f"Total examples before split: {len(examples):,}")

    print("\nSplitting into train/eval (90/10 stratified by scenario)...")
    train_examples, eval_examples = stratified_split(examples, eval_ratio=0.10)

    print("\nWriting output files...")
    OUT_DIR.mkdir(exist_ok=True)
    write_jsonl(OUT_DIR / "training_data.jsonl", train_examples)
    write_jsonl(OUT_DIR / "eval_data.jsonl", eval_examples)

    print(f"\nDone. {len(train_examples):,} train | {len(eval_examples):,} eval")
    print("\nQuick sanity check — first training example:")
    sample = train_examples[0]
    print(f"  Messages: {len(sample['messages'])} turns")
    print(f"  Tools: {[t['function']['name'] for t in sample['tools']]}")
    sys_len = len(sample['messages'][0]['content'])
    print(f"  System prompt length: {sys_len} chars")
    has_tool_call = any(
        "tool_calls" in m for m in sample["messages"] if m["role"] == "assistant"
    )
    print(f"  Contains tool call: {has_tool_call}")


if __name__ == "__main__":
    main()
