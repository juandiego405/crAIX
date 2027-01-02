<p align="center"><img src="docs/craix_logo.png" width="220" alt="crAIX"></p>

# crAIX: camera traps with AI

[Español](README.md) · **English**

**Version 0.4.2** · Open source ([GPL-3.0](LICENSE)) · Interface in Spanish, English, Portuguese and French · Works offline

crAIX takes a camera trap survey from the memory cards to the report. It detects and counts animals, suggests the species, guides human review, and calculates
sampling effort, independent events, relative abundance, activity patterns and detection matrices. It is made for biologists and monitoring teams; no programming
is needed.

Detection, species identification, counting and analysis run on your own computer. The AI assistant is optional: if you connect it to a remote provider, the text
and images it looks at are sent to that provider.

Author: [Juan Diego Sánchez Cardona](https://www.linkedin.com/in/juan-diego-s%C3%A1nchez-cardona-973844229/), mechatronics engineer in the Technology department of
Mineros Aluvial S.A.S. BIC (Colombia). Developed with the collaboration of the company's Ecosystems department.

## What it does

| Stage | What crAIX does | What the person decides |
|---|---|---|
| 1. Process | MegaDetector separates animals, people and empty files in videos and photos, follows each animal and counts individuals | – |
| 2. Review | Shows each file with its bounding box | Approves, corrects, draws a missed animal |
| 3. Identify species | SpeciesNet suggests the species, with a geofence by country. A visual memory suggests species from the animals you already confirmed | Accepts or corrects |
| 4. Summary | Videos with each animal boxed and named; a local multimodal model (Qwen3.5 4B) watches the videos and suggests behaviours | Confirms the behaviours |
| Analytics | Effort, events, abundance, activity, maps, reports and exports | Enters installation dates and criteria |
| Traceability | Timeline of who decided what, with undo and redo | – |

## Ecological analysis

Formulas are in [`docs/analitica.md`](docs/analitica.md) (in Spanish).

- **Sampling effort**: camera-days (trap nights) and station-days, from the installation and removal dates you enter, minus camera failures. It is never inferred
  from the first and last photo.
- **Independent events**: 30 minutes by default. You can change the interval and compare results across thresholds.
- **Relative abundance index (RAI)**: events per 100 camera-days, for the survey and for each site.
- **1 / 0 / NA detection matrix** by species, site and occasion, for occupancy models. A 0 requires a working camera and a complete review.
- **Richness**: accumulation, rarefaction, sample coverage and Hill numbers.
- **Activity patterns**: diurnal, crepuscular or nocturnal, from the actual height of the sun.
- **Tables for R and Excel**: records, events, effort, RAI, matrix, site covariates and species curve.
- **Exports**: Camtrap DP 1.0.2, Darwin Core Archive, SiB Colombia templates, Timelapse, Excel, CSV, Word and PDF.

## Behaviour analysis in video, on your computer

crAIX includes a **local multimodal model**, [Qwen3.5 4B](https://huggingface.co/Qwen/Qwen3.5-4B), that looks at the videos and suggests what each animal is doing. It
runs with [llama.cpp](https://github.com/ggml-org/llama.cpp) on your own computer: no cost, no internet, and the videos never leave it.

- **Behaviours it suggests:** carrying something in its mouth, with young, interacting, eating or drinking, foraging on the ground, running, on a branch or trunk,
  flying, scratching, grooming or marking, looking at the camera, several animals, and moving through. It also writes a short description.
- **A person decides:** everything stays as a suggestion until someone confirms or corrects it. Results export to CSV.
- **Installed by default** on Windows: the installer includes it, and `instalar.bat` downloads it (3.4 GB, once).
- **For more detail**, INGA describes one video moment by moment with the AI you connect.

In a small test with 17 videos from one region it found the 22 behaviours present and made up two. Details in [`docs/comportamiento.md`](docs/comportamiento.md) (in Spanish).

## What it does not do

- It does not estimate density or occupancy corrected for detectability. It prepares the tables so you can do it in R.
- It does not recognise individual animals.
- It has no central server or web version, and several computers cannot edit the same survey at once. Teams take turns on a shared folder or split the cameras.
- It does not publish data on its own.

## INGA, the optional assistant

INGA is crAIX's AI agent. It looks at doubtful cases, proposes corrections, operates crAIX on request and prepares reports. **INGA proposes and a person decides.** It
connects to your Claude or ChatGPT account, or to a local model. crAIX can also be used from other programs compatible with MCP.

## How it compares

Checked on 2 January 2027 against each project's own pages. Every tool changes, so check its site before choosing. If something is wrong, please open an issue.

| | crAIX | [AddaxAI](https://www.addaxai.com/) | [Timelapse](https://timelapse.ucalgary.ca/) | [Camelot](https://camelot-project.readthedocs.io/) | [Wildlife Insights](https://www.wildlifeinsights.org/) |
|---|---|---|---|---|---|
| Where it runs | Your computer | Your computer | Your computer | Your computer or local network | Cloud |
| System | Windows; Linux experimental | Windows, macOS, Linux | Windows | Windows, macOS, Linux | Browser |
| AI models | MegaDetector v5a, SpeciesNet and Qwen3.5 4B (behaviour) | 53 models, several regional | Imports results from AddaxAI or MegaDetector | Not listed in its introduction | Its own, in the platform |
| Video | Yes | Yes | Yes | Not checked | Not directly |
| Trap nights | Dates you enter, minus failures | First to last file | In your own analysis | Not checked | Not checked |
| Team work | Turns, or split cameras | Split deployments, then merge | Not checked | Several people at once | Online, by project |
| Camtrap DP export | Yes | Yes | Not checked | Not checked | Not checked |
| Conversational assistant | Yes, optional | Not mentioned | Not mentioned | Not mentioned | Not mentioned |

**Choose another tool if** you need macOS or a regional species model (AddaxAI), highly customisable manual tagging (Timelapse), several people working at the same
time (Camelot), or a shared global platform (Wildlife Insights). For occupancy and density models, use [camtrapR](https://cran.r-project.org/package=camtrapR).

**crAIX fits best when** one person or a small team wants to go from the cards to the report in a single program, with effort based on real installation dates,
SiB Colombia templates and a record of every decision.

crAIX is a young project. It has no published accuracy study yet, so test it with your own species and cameras.

## Install

Windows 10 or 11 (64-bit) and about 20 GB of disk space. Recommended: 16 GB of memory and an NVIDIA card; it also works without one, more slowly.

- **With the installer:** it includes all the models, behaviour included. Ask the author for it.
- **From the code:** Python 3.10. Follow the [installation steps](README.md#instalación) (in Spanish).

To switch to English, use the language menu at the top right.

## Documentation

The documentation is in Spanish; the in-app help is in all four languages. Translations were made with AI help, so corrections are welcome.

- [Full list of features](docs/funciones.md)
- [Architecture atlas](docs/atlas.md), with diagrams and links to the code
- [Code, API and MCP catalogue](docs/catalogo-tecnico.md)
- [Technical audit](docs/auditoria-arquitectura.md)
- [How to cite crAIX](CITATION.cff)
