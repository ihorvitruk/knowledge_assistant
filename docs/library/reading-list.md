# Reading list

What goes into `library/`: the practical knowledge needed when there is no internet to search.
Medicine and first aid, physics, chemistry, astronomy, and how-to knowledge: fire, water, food,
safe and poisonous plants, shelter, repair.

Books hold the practical guides; ZIM files from Kiwix add reference works. ZIM files do not count
toward the ~2 GB book limit: they are searched through Kiwix, not indexed by us.

Status: proposed by Claude, not yet chosen by Ihor. Sizes are as listed on
https://download.kiwix.org/zim/ on 2026-11-18.

## ZIM files (`library/zim/`)

### Core

| File | Size | What it adds |
| --- | --- | --- |
| `wikipedia_en_all_nopic_2026-06.zim` | 49 GB | English Wikipedia, text only (already downloading) |
| `zimgit-post-disaster_en_2024-05.zim` | 615 MB | guides for disaster and post-disaster situations |
| `zimgit-medicine_en_2024-08.zim` | 67 MB | practical medicine guides |
| `zimgit-water_en_2024-08.zim` | 20 MB | finding and treating water |
| `zimgit-food-preparation_en_2025-04.zim` | 93 MB | preparing and keeping food |
| `zimgit-knots_en_2024-08.zim` | 27 MB | knots |
| `appropedia_en_all_maxi_2026-02.zim` | 555 MB | appropriate technology: build and fix things with simple means |
| `mdwiki_en_all_maxi_2025-11.zim` | 2.1 GB | medical articles from WikiProjectMed |
| `outdoors.stackexchange.com_en_all_2026-10.zim` | 135 MB | questions and answers on the outdoors and wilderness skills |

### Science textbooks

| File | Size | What it adds |
| --- | --- | --- |
| `libretexts.org_en_med_2025-01.zim` | 1.1 GB | open medicine textbooks |
| `libretexts.org_en_chem_2025-01.zim` | 2.0 GB | open chemistry textbooks |
| `libretexts.org_en_phys_2026-01.zim` | 534 MB | open physics textbooks |
| `astronomy.stackexchange.com_en_all_2026-10.zim` | 188 MB | astronomy questions and answers |

### Optional, larger

| File | Size | What it adds |
| --- | --- | --- |
| `wikibooks_en_all_nopic_2026-10.zim` | 3.3 GB | open books and how-to guides on many subjects |
| `ifixit_en_all_2025-12.zim` | 3.3 GB | repair guides for devices and tools |
| `diy.stackexchange.com_en_all_2026-10.zim` | 1.9 GB | home repair and building |
| `gardening.stackexchange.com_en_all_2026-10.zim` | 890 MB | growing food |
| `cooking.stackexchange.com_en_all_2026-10.zim` | 227 MB | cooking |
| `energypedia_en_all_nopic_2026-06.zim` | 689 MB | small-scale energy: solar, biogas, stoves |

Core plus textbooks is about 7.5 GB on top of Wikipedia; everything listed is about 18 GB.

In the library: Wikipedia, every Core file and every science textbook file, downloaded on 2026-11-19
and checked against the sha256 Kiwix publishes. The optional files are not downloaded.

## Books (`library/books/`)

Downloaded on 2026-11-19 unless marked otherwise; every file was checked for a text layer.

| Book | Source | Subject | Status |
| --- | --- | --- | --- |
| ATP 3-50.21 Survival (2018, successor of FM 21-76) | US Army, copy at https://irp.fas.org/doddir/army/atp3-50-21.pdf | survival: fire, water, food, shelter, edible and poisonous plants | in library |
| The Ship Captain's Medical Guide, 22nd edition | UK Maritime and Coastguard Agency, https://www.gov.uk/government/publications/the-ship-captains-medical-guide | medical care with no doctor on hand | in library, 15 chapter files; this edition is withdrawn and replaced by the 23rd |
| College Physics 2e | OpenStax, https://openstax.org | physics | in library |
| Chemistry 2e | OpenStax, https://openstax.org | chemistry | in library |
| Astronomy 2e | OpenStax, https://openstax.org | astronomy | in library |
| Anatomy and Physiology 2e | OpenStax, https://openstax.org | the human body | in library |
| SAS Survival Handbook, revised edition (2009) | a commercial book (Ihor's own copy) | survival | removed on 2026-12-21: the library keeps only books that may be shared; lessons 4 to 12 still name it, because it was in the library when they were written |
| Where There Is No Doctor | Hesperian, https://hesperian.org | village medicine and first aid | not downloaded: the full PDF is sold; chapters can be read free on the Hesperian HealthWiki |
| Where There Is No Dentist | Hesperian, https://hesperian.org | dental care | not downloaded, same reason |
| Where Women Have No Doctor | Hesperian, https://hesperian.org | women's health | not downloaded, same reason |

The OpenStax PDFs are large because of their images; their text is a small share of the size.
