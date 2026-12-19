# Science Reel media sources

This branch expands media discovery for the Science Reel workflow.

## How the 50-source catalogue is used

All 50 registered domains are sent to Exa as domain-scoped image research sources for each image scene. Exa returns relevant pages; the pipeline then attempts to extract the pages' embedded original images (Open Graph, Twitter image metadata, and image elements). This is a best-effort website retrieval path, not 50 separate official API integrations.

## Direct API adapters

The code also has direct adapters for:
- Openverse
- Wikimedia Commons
- Internet Archive
- Pixabay (optional `PIXABAY_API_KEY`)
- Pexels (optional `PEXELS_API_KEY`)
- NASA Image and Video Library (space topics)
- Library of Congress
- GBIF occurrence media
- NLM Open-i
- Smithsonian Open Access (optional `SMITHSONIAN_API_KEY`)
- Europeana (optional `EUROPEANA_API_KEY`)

Optional secrets can be added to the repository's `YT_TOKEN_ID` environment. Missing optional keys do not stop the workflow; that adapter returns no results.

## Scene workflow

1. Exa research and Gemini-approved Hindi script.
2. Gemini creates the scene-by-scene visual plan.
3. Each scene gets its own image or video search, separate file prefix, and scene ID.
4. Article images from the original research URLs are tried on the first image scene.
5. Gemini may mark a scene with `article_screenshot_collage=true`; if at least two source pages can be opened, Playwright captures 2–3 actual pages and builds a 1080×1920 collage.
6. Image scenes are judged only against media retrieved for that scene. If no suitable media is found, the pipeline tries a Gemini-generated image and otherwise creates an explicit stat-card fallback.
7. A missing video scene gets an explicit illustrative stat-card fallback. The renderer does not append unrelated media leftovers to the storyboard.

## Limits and cautions

- Exa domain search is one broad retrieval route across the 50 registered domains; it does not mean every site returns an image on every run.
- Some websites block automated access, require login/API keys, use JavaScript-only galleries, or publish only licensed assets. Those results can be unavailable.
- Some catalogue sources are reached through Exa page retrieval rather than their own API. Their status is shown in `data/science_media_sources.json`.
- The workflow records source/page URLs where available, but license/attribution metadata is not yet normalized for every provider. Review usage rights before public posting.
- The article collage requires at least two accessible research URLs. It is omitted rather than fabricated when fewer than two pages can be captured.
- No production run or public upload has been started by this change.

## Registered domains

- NASA Image and Video Library — images.nasa.gov (active)
- NASA Scientific Visualization Studio — svs.gsfc.nasa.gov (exa_domain_search)
- ESA Multimedia — esa.int (exa_domain_search)
- JPL Image Library — jpl.nasa.gov (exa_domain_search)
- Hubble / STScI — hubblesite.org (exa_domain_search)
- ESO — eso.org (exa_domain_search)
- NOAA Photo Library — noaa.gov (exa_domain_search)
- NOAA Ocean Exploration — oceanexplorer.noaa.gov (exa_domain_search)
- USGS Multimedia Gallery — usgs.gov (exa_domain_search)
- Copernicus Data Space — dataspace.copernicus.eu (exa_domain_search)
- NASA Earth Observatory — earthobservatory.nasa.gov (exa_domain_search)
- UNEP — unep.org (exa_domain_search)
- Smithsonian Open Access — si.edu (active)
- Library of Congress — loc.gov (active)
- Europeana — europeana.eu (active)
- Internet Archive — archive.org (active)
- Wikimedia Commons — commons.wikimedia.org (active)
- Openverse — openverse.org (active)
- Pixabay — pixabay.com (active)
- Pexels — pexels.com (active)
- GBIF — gbif.org (active)
- NLM Open-i — openi.nlm.nih.gov (active)
- CDC Public Health Image Library — cdc.gov (exa_domain_search)
- NCI Visuals Online — visualsonline.cancer.gov (exa_domain_search)
- NIH Image Gallery — nih.gov (exa_domain_search)
- Wellcome Collection — wellcomecollection.org (exa_domain_search)
- EMBL Image Library — embl.org (exa_domain_search)
- BioImages — bioimages.org.uk (exa_domain_search)
- BioIcons — bioicons.com (exa_domain_search)
- Natural History Museum Collections — nhm.ac.uk (exa_domain_search)
- USDA ARS Image Gallery — ars.usda.gov (exa_domain_search)
- FAO Digital Media Hub — fao.org (exa_domain_search)
- CGIAR multimedia — cgiar.org (exa_domain_search)
- National Agricultural Library — nal.usda.gov (exa_domain_search)
- CERN — home.cern (exa_domain_search)
- Fermilab — fnal.gov (exa_domain_search)
- NIST — nist.gov (exa_domain_search)
- NSF Multimedia — nsf.gov (exa_domain_search)
- US Department of Energy — energy.gov (exa_domain_search)
- Materials Project — materialsproject.org (exa_domain_search)
- PubChem / NCBI — pubchem.ncbi.nlm.nih.gov (exa_domain_search)
- NOAA Science on a Sphere — sos.noaa.gov (exa_domain_search)
- ViewSpace — viewspace.org (exa_domain_search)
- NASA Image and Video API — images.nasa.gov (active)
- OpenStax — openstax.org (exa_domain_search)
- Zenodo — zenodo.org (exa_domain_search)
- National Archives — archives.gov (exa_domain_search)
- Science Photo Library — sciencephoto.com (exa_domain_search)
- Getty / editorial media — gettyimages.com (exa_domain_search)
- Wikimedia Commons video — commons.wikimedia.org (active)
