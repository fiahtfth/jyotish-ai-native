# Licensing notes — read before deploying

This app combines components with strong copyleft licenses. **Do not assume a closed-source commercial launch is permitted.**

| Component | License | Impact |
|---|---|---|
| PyJHora 5.0.0 | **AGPL-3.0-or-later** | No longer a runtime dependency: it is installed only for development and tests (`backend/requirements-dev.txt`) as the parity oracle. But parts of its rules and tables were **ported into this project** (`tajaka`, `chesta`, `ishta`, `sudarshana`, `saham`, `narayana`, `yogini`, `almanac`, parts of `shadbala`, `ashtakavarga`, `relations`, `vimshopaka`, the Ashtakoota tables), so those modules are derived works: serving this app over a network means offering the app's source (including your backend) to its users under AGPL-3.0. |
| OpenJyotish (architecture reference only) | GPL-3.0 | We studied its pipeline design but copied no code — GPL obligations attach only if you reuse its code. |
| Swiss Ephemeris (via pyswisseph) | AGPL-3.0 **or** paid commercial license | AGPL requires source disclosure; a commercial Swiss Ephemeris license is the alternative for proprietary deployment. |
| Swiss Ephemeris data files (`backend/data/ephe/*.se1`: sepl_18, semo_18, seas_18) | AGPL-3.0 **or** paid professional licence (Astrodienst) | Bundled in the repo so calculations use the Swiss (not Moshier) ephemeris and are shipped with every deployment. Same terms as the library: AGPL source offer, or buy the Swiss Ephemeris Professional licence for proprietary use. Files cover 1800-2400 AD. |
| This project's code | **AGPL-3.0 terms apply** | Required by the Swiss Ephemeris terms chosen and by the code ported from PyJHora. No root `LICENSE` file has been added yet; that is the project owner's decision. |

## Practical guidance

- **Internal / personal use or open-sourced AGPL-3.0 release**: current setup is fine as-is.
- **Proprietary commercial product**: you would need (a) a commercial Swiss Ephemeris license and (b) replacing the modules ported from PyJHora with clean-room code (removing PyJHora from the runtime did not remove its licence from the ported code), or a separate unbundled AGPL service boundary — get real legal advice.
- The app's own text, prompts, and UI are yours; classical texts (BPHS etc.) are public-domain translations — keep citations accurate and do not fabricate them (the verifier rejects invented citations).
