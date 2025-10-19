<a name="readme-top"></a>

<!-- PROJECT SHIELDS -->

[![Contributors][contributors-shield]][contributors-url]
[![Forks][forks-shield]][forks-url]
[![Stargazers][stars-shield]][stars-url]
[![Issues][issues-shield]][issues-url]

<p align="center">
  <img src="assets/logo-no-background.png" alt="Logo" style="height: 50%; width: 50%; object-fit: contain;" />
</p>

<div align="center">
  <h3>ITC-2007 Track 3 University Course Timetabling</h3>
  <p>
    A modern Python-based hybrid solver combining OR-Tools CP-SAT, Variable Neighborhood Descent (VND),
    and Penalty-Guided Perturbation (PGP) heuristics</b>.
    <br />
    <a href="#about-the-project">Learn More</a> ·
    <a href="https://github.com/GiangHoGoVap/trojans/issues">Report Bug</a> ·
    <a href="https://github.com/GiangHoGoVap/trojans/pulls">Request Feature</a>
  </p>
</div>

---

## 📘 Table of Contents

-   [About the Project](#about-the-project)
    -   [Algorithm Overview](#algorithm-overview)
    -   [Built With](#built-with)
-   [Project Structure](#project-structure)
-   [Getting Started](#getting-started)
    -   [Installation](#installation)
    -   [Running the Solver](#running-the-solver)
-   [Usage](#usage)
-   [Contributing](#contributing)
-   [Contact](#contact)

---

## 📌 About the Project

**trojans** is an advanced hybrid solver for the **ITC-2007 Track 3 University Course Timetabling Problem**, written in **Python**.

It integrates:

-   **Feasible Initialization** using Google OR-Tools **CP-SAT** model.
-   **Variable Neighborhood Descent (VND)** intensification using:

    -   N1 – Single-event SimpleSwap moves
    -   N2 – Kempe-chain based swaps with Min-Cost Max-Flow for room reassignment.

-   **Penalty-Guided Perturbation (PGP)** diversification that perturbs high-penalty events adaptively.

This framework combines **exact feasibility** with **metaheuristic search** for competitive results on benchmark instances.

---

### ⚙️ Algorithm Overview

| Phase | Method               | Description                                                                       |
| :---- | :------------------- | :-------------------------------------------------------------------------------- |
| 1️⃣    | **CP-SAT**           | Generates an initial feasible timetable using OR-Tools constraint solver.         |
| 2️⃣    | **VND (N1↔N2)**      | Iteratively improves solution through two neighborhoods.                          |
| 3️⃣    | **PGP**              | Perturbs penalized events using probabilistic ranking and re-intensifies locally. |
| 🔁    | **Adaptive Control** | Dynamically adjusts perturbation strength η to escape local minima.               |

---

### 🛠️ Built With

-   🐍 **Python 3.10+**
-   🧮 **Google OR-Tools CP-SAT**
-   ⚙️ **Custom VND & PGP operators**
-   📦 Standard Python libraries (`argparse`, `time`, `random`, `copy`)

---

## 🗂 Project Structure

```
trojans/
├── main.py                      # Main entry: CP-SAT + VND + PGP orchestration
│
├── header/
│   └── faculty.py               # Faculty data structure, ITC-2007 parser
│
├── vnd_pgp/                     # Metaheuristic components
│   ├── evaluation.py            # Cost function & feasibility checks
│   ├── neighborhoods.py         # N1 (SimpleSwap) + N2 (KempeSwap + MCMF)
│   ├── pgp.py                   # Penalty-Guided Perturbation operator
│   ├── cp_sat.py                # OR-Tools CP-SAT feasible solver
│   └── utils.py                 # Helper algorithms (flow, graphs, etc.)
│
├── data/                        # ITC-2007 .ctt input files
│
└── assets/
    └── logo-no-background.png
```

---

## 🚀 Getting Started

### 📦 Installation

Clone this repository:

```bash
git clone https://github.com/GiangHoGoVap/trojans.git
cd trojans
```

Install dependencies:

```bash
pip install ortools
```

---

### ▶️ Running the Solver

Run on any ITC-2007 input file:

```bash
python main.py data/comp01.ctt output/comp01.out --time_limit 900 --verbose
```

#### Optional Parameters:

| Argument       | Description                                      | Default |
| -------------- | ------------------------------------------------ | ------- |
| `--time_limit` | Global runtime limit (seconds)                   | `1800`  |
| `--vnd_time`   | Time per VND intensification                     | `60`    |
| `--eta_min`    | Minimum perturbation strength                    | `4`     |
| `--eta_max`    | Maximum perturbation strength                    | `20`    |
| `--q`          | Number of top penalized events considered in PGP | `30`    |
| `--phi`        | Exponent for rank-based selection probability    | `4.0`   |
| `--verbose`    | Print detailed log output                        | _(off)_ |

---

## 🧪 Usage

Typical workflow:

1. Prepare an **ITC-2007 Track 3** input file (`.ctt`).
2. Run `main.py` with chosen parameters.
3. The solver will:

    - Construct an initial feasible timetable with CP-SAT.
    - Apply repeated **VND + PGP** loops.
    - Output the final `.out` file.

Example output:

```
[INIT] Feasible initial solution with cost = 145
[VND] Improved -> cost 120.0
[PGP] Perturbing 6 penalized events among top 30
[GLOBAL] New best solution found: 98
[END] Best cost=95 after 42 perturbations (840.3s elapsed)
```

---

## 🤝 Contributing

Contributions are welcome!
To contribute:

1. Fork this repository.
2. Create your feature branch:
   `git checkout -b feature/amazing-idea`
3. Commit your changes:
   `git commit -m "Add amazing-idea"`
4. Push the branch:
   `git push origin feature/amazing-idea`
5. Open a pull request.

---

## 📫 Contact

Tam Nguyen – <a href="mailto:minhtam27022001@gmail.com"><img align="center" src="https://www.vectorlogo.zone/logos/gmail/gmail-icon.svg" alt="email" height="20" /></a>
📧 [minhtam27022001@gmail.com](mailto:minhtam27022001@gmail.com)

Project Link: [https://github.com/GiangHoGoVap/trojans](https://github.com/GiangHoGoVap/trojans)

---

## 🏆 References

-   ITC-2007 Benchmark: [http://www.cs.qub.ac.uk/itc2007/](http://www.cs.qub.ac.uk/itc2007/)

---

<p align="right">(<a href="#top">back to top</a>)</p>

<!-- MARKDOWN LINKS & IMAGES -->

[contributors-shield]: https://img.shields.io/github/contributors/GiangHoGoVap/trojans.svg?style=for-the-badge
[contributors-url]: https://github.com/GiangHoGoVap/trojans/graphs/contributors
[forks-shield]: https://img.shields.io/github/forks/GiangHoGoVap/trojans.svg?style=for-the-badge
[forks-url]: https://github.com/GiangHoGoVap/trojans/network/members
[stars-shield]: https://img.shields.io/github/stars/GiangHoGoVap/trojans.svg?style=for-the-badge
[stars-url]: https://github.com/GiangHoGoVap/trojans/stargazers
[issues-shield]: https://img.shields.io/github/issues/GiangHoGoVap/trojans.svg?style=for-the-badge
[issues-url]: https://github.com/GiangHoGoVap/trojans/issues
