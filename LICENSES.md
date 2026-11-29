# Dependency and data licenses

| Component | License or origin | Current use |
| --- | --- | --- |
| [Swiss Ephemeris](https://www.astro.com/swisseph-download/doc/swephprg.pdf) and bundled `*.se1` files | AGPL-3.0 or the Astrodienst professional license | The repository contains no evidence of a purchased professional license. The open-source terms are the documented dependency basis. |
| [pyswisseph](https://github.com/astrorigin/pyswisseph) | AGPL-3.0 | Python binding used for chart and transit calculations. |
| [PyJHora 5.0.0](https://github.com/naturalstupid/PyJHora) | AGPL-3.0-or-later | **Development and test dependency only** (`backend/requirements-dev.txt`): the oracle of the parity tests. The app does not import it at runtime and it is not installed in deployments. Parts of its rules were ported into this project's own modules (see below); those ports are derived works under AGPL-3.0. |
| Native ports of PyJHora rules (`backend/app/astro`: `tajaka`, `chesta`, `chesta_tables`, `ishta`, `sudarshana`, `saham`, `narayana`, `yogini`, `almanac`, parts of `shadbala`, `ashtakavarga`, `relations`, `vimshopaka`, and the Ashtakoota tables in `matching`) | AGPL-3.0 (ported from PyJHora, AGPL-3.0-or-later) | Parity-first ports with provenance comments in each module; the project as a whole is distributed under AGPL-3.0. |
| [O*NET database](https://www.onetcenter.org/database.html) | CC BY 4.0 | Career catalog and task descriptions. Attribution is included with the catalog. |
| [GeoNames](https://www.geonames.org/export/) | CC BY 4.0 | Place names and coordinates used for autocomplete. |

Because Swiss Ephemeris (via pyswisseph) and the code ported from PyJHora are both AGPL, the combined work must be offered under AGPL-3.0 terms when it is distributed or served over a network. The repository does not yet contain a root `LICENSE` file; adding one is the project owner's decision. Any commercial licensing arrangement still requires a decision by the project owner. See [deployment licensing notes](docs/LICENSING.md) for the existing dependency analysis.
