# Licensing

Copyright (C) 2026 olivier-2018 (https://github.com/olivier-2018)

This repository is **open source**, under two OSI-approved licences: the platform under the GNU Affero General Public License, version 3 only, and the two client packages under the MIT licence. The platform is also available under a **commercial licence**, and commercial services are offered for every part, including the MIT ones.

## Contents

1. [Which licence covers which part](#which-licence-covers-which-part)
2. [What the licences mean, in short](#what-the-licences-mean-in-short)
3. [Commercial licence for the platform](#commercial-licence-for-the-platform)
4. [Commercial services](#commercial-services)
5. [Contributions](#contributions)
6. [Earlier versions](#earlier-versions)
7. [Contact](#contact)

## Which licence covers which part

| Part | Licence | Licence text |
| --- | --- | --- |
| Everything in this repository **except** the two packages below: the API and admin applications (`apps/`), the evaluation tools and the public evaluation packs (`evals/`, including `evals/packs/data/`), deployment files (`deploy/`), documentation (`docs/`), scripts (`scripts/`) and the files at the root | **GNU AGPL-3.0-only** (SPDX: `AGPL-3.0-only`) | [`LICENSE`](LICENSE) |
| The chat widget (`packages/widget/`) | **MIT** (SPDX: `MIT`) | [`packages/widget/LICENSE`](packages/widget/LICENSE) |
| The API contract (`packages/contract/`): the API description and the types clients use | **MIT** (SPDX: `MIT`) | [`packages/contract/LICENSE`](packages/contract/LICENSE) |

Not covered by these licences:

- **Private evaluation packs.** They are not part of this repository (they live in a git-ignored folder or elsewhere) and remain the property of their owner.
- **Third-party software** used by this project, under their own licences.
- **Language and embedding models**, under the terms of their publishers.

### AGPL notice

For the parts under the GNU AGPL:

> This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License as published by the Free Software Foundation, version 3 of the License only.
>
> This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU Affero General Public License for more details.
>
> You should have received a copy of the GNU Affero General Public License along with this program. If not, see <https://www.gnu.org/licenses/>.

## What the licences mean, in short

This summary is for orientation; the licence texts are what count.

- **AGPL-3.0-only (the platform):** anyone may use, study, change and run it, including commercially. Whoever **distributes** it, or runs a **modified** version that people use **over a network**, must make the complete source of that version available to them, under the same licence.
- **MIT (widget and contract):** anyone may use them for any purpose, including in closed and commercial products, as long as the copyright notice and licence text are kept. Embedding the widget in a website, or writing a client against the contract, creates no obligation beyond that.
- The widget and other clients talk to the platform over its HTTP API; using them does not put a website or an application under the AGPL.

## Commercial licence for the platform

The parts under the AGPL are also available under a **commercial licence**, for organisations that want to use them without the AGPL's obligations, for example to keep their changes private or to include the platform in a closed product or service. A commercial licence can also include support, a warranty and agreed liability terms, which the AGPL excludes.

This is possible because one copyright holder owns the code (see [Contributions](#contributions)). Terms are agreed case by case: see [Contact](#contact).

## Commercial services

Offered for every part of the project, the MIT-licensed widget and contract included:

| Service | What it covers |
| --- | --- |
| **Integration help** | Embedding the widget in a website, connecting it to an existing backend, adapting its look |
| **Custom development** | Features or adaptations a customer needs: framework wrappers, extra events, accessibility work, custom clients built on the contract, platform extensions |
| **RAG customisation** | Preparing an assistant's documents, tuning retrieval and measuring answer quality |
| **Support subscriptions** | Answers within agreed response times, help with upgrades, priority bug fixes |
| **Warranty and indemnity** | Contractual guarantees and liability terms, which the open-source licences exclude |
| **Training and consulting** | Workshops on running, extending and customising the platform |
| **Sponsored features** | A feature paid for by one sponsor and released for everyone |

Enquiries: see [Contact](#contact).

## Contributions

Contributions from others are welcome, but are merged only after their author has signed the **[Contributor License Agreement (CLA)](CLA.md)**. It assigns the copyright of the contribution to the project's copyright holder, so that the whole platform can keep being offered under both the AGPL and a commercial licence. How to sign: [CONTRIBUTING.md](CONTRIBUTING.md#contributor-license-agreement-cla).

## Earlier versions

Everything published in this repository **before** the commit that introduced this file was licensed under the MIT licence, and remains available under it to those who received it. This file and the licences above apply from that commit on.

## Contact

For a commercial licence, commercial services or any question about licensing, use this repository's **GitHub Discussions**: start with the pinned post **[How to make a commercial enquiry](https://github.com/olivier-2018/agentic-ai-assistant/discussions/9)**, which explains what to include.

Discussions are public: post only a short description of what you need, without confidential details. Details, terms and contracts are then handled privately.
