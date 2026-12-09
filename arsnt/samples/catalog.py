"""The sample data sets: where each comes from, its licence, its files and what it is for (#144).

Only data whose terms are clear, so the input of every test case can be shared (#267): OPM's opm-tests (ODbL) and
Equinor's Volve (the Equinor Open Data Licence, based on CC BY 4.0: share with credit, don't sell).

ARSNT never redistributes these files: `arsnt samples fetch` downloads each from its original public source and checks
its sha256; what ARSNT made from them (Norne's monthly history) is rebuilt locally by `arsnt samples derive`
(arsnt/samples/derived.py). Paths are relative to the samples folder (`arsnt samples where`), laid out as the data
library the tests were developed on.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

@dataclass(frozen=True)
class File:
    path: str                    # relative to the samples folder
    sha256: str
    size: int
    url: str | None = None       # None: not downloaded (a manual data set, or a file inside an archive)


@dataclass(frozen=True)
class Dataset:
    name: str
    title: str
    kind: str                    # download | git | manual | derived
    folder: str                  # relative to the samples folder
    licence: str
    credit: str
    source: str                  # where a person finds it (a page, not always the file)
    holds: str
    use: str                     # what ARSNT tests on it (issues, testing/ scripts)
    files: tuple[File, ...] = ()
    derived: tuple[str, ...] = ()        # files `arsnt samples derive` writes (relative paths)
    needs: tuple[str, ...] = ()          # data sets derive reads
    note: str = ""
    git: dict = field(default_factory=dict)      # kind git: url, commit, sparse folders
    unzip: dict = field(default_factory=dict)    # archive path -> folder it is unpacked into


VOLVE_FILES = {   # VOLVE_2016.DATA and the 32 files it includes (Equinor's Volve data village), sha256 and size
    "ACTNUM_2013": ("a57fbe3355042c9a40779d0353363d22f286637d8935c754abb2c0a9965df202", 6262212),
    "CONTACT_MAIN-NW-AP2014.GRDECL": ("10690e17310ee1e3f72a089ba99ddcbc9449a1e3b536ba8506754d856710d3b7", 588),
    "EQLNUM_2013": ("b0b5799cba3cd357e8a945a361158caa2af8b079dd9ba7a1db0583e868d16d66", 6262212),
    "F-12_NOV_10_TEST_2.Ecl": ("fd946f3017c7a196f9fbb2f2299f72d1838713a7dceb01d043d7283723118c9f", 428900),
    "FAULT_MAIN-F12-F14-AP2014.GRDECL": ("deebfa40e123e030d87f32c111e5d851bc02c4363d47ae6aa060fc555fb9ec5d", 521),
    "FAULT_MAIN-F14-AP2014.GRDECL": ("f0c71b59ebb2ebbae680947b0c88c026790ed7fbafd6a96f77ee360d270eb30c", 830),
    "FAULT_NW-15NOV13.GRDECL": ("04478a12c40907baf28fd070b2a49fb328a51ce6445f55c40a8b72de994517d8", 3637),
    "FAULT_NW_NEG.GRDECL": ("5ffd0311225d68138cf62aa0f43c5e250d1e544ac92ae2e531baf9e825f75dba", 1570),
    "FIPNUM13_REMOVAL": ("a0369c527911eb852a0faf00599b19c6dd5d93b5b7ff3c43ad80a81582b76536", 2396),
    "FIPNUM_2013": ("17aa5eb91e365757e5a3dd11488c06e04ee5180705967407708fcf39c4c8d3ba", 6262212),
    "FLUXNUM_2013": ("407306459b209ebf73d0b5427ea0faae97fc16718a821dd50a1c647d98c4151f", 6262213),
    "GRID_postF1B_Nov2013_locupd_12112013.grdecl": ("4866b8d166b3262bb3be35124137fd9ada90d6c649b96e1229da137543df9054",
                                                    68535254),
    "i_f5_7_ju.ecl": ("5c5ecc8e2a4672cb4f328c73201b99b216f5e941aea25936b3b0d0e97dc403ed", 3589),
    "KLOGH_NW": ("51ae65edef2d9c7e853c791ce46f0dc9447508f1af473f141aef8eb5516fa320", 11705411),
    "MOD2010_VOLVE_AMAP2012_WELLS_IOR_N_UPPERHUGIN_L-F15D.SCH":
        ("db00702eae8ed1ef7d710f2643363968bc40d98bf305dccf1a375a5ac0a76896", 8132),
    "MOD2013_VOLVE_HM_NTRANS_BASE-SHUT-DEF-F11-BHP-F12-3.SCH":
        ("9f3f340816798e7cd713c5752a54aa9dc55515f783184426d45441fee5bf6ef3", 54216),
    "MOD2013_VOLVE_NW-OPTIONS-SHUT-PF1C_H.SCH": ("33793053c8ac288f8710a05db57acb9b64fc2bbe0bb600e80f750506744f6883",
                                                 13293),
    "PERMZ_NW": ("638eb926ad730c5586cba774b8e8e81ff558f504c1c4acdef24a1768ec450837", 11705411),
    "PHIF_NW": ("77c5df07007621f168c777af6f23624f9c51eddef8078ab660fb37073833fe9e", 11705410),
    "pp03_KRW": ("45e3b99de6e1e723dab01957a1df45ced289ec5ee531f5db980a31ce0a89491f", 11705422),
    "pp03_SORW": ("6a22f290fb8e1e423a4381070990e1f8abf32fd1317b177afe030e3a04b2fc8d", 11705423),
    "pvt_input_new_combined_PVDG_020610_perch_water_2914m.E100":
        ("57bbe278ae1e61000e08d5f65e70b88ac95e487dbd5d0b69797c35984fff8b38", 44166),
    "PVTNUM_2013": ("cc9425ff96cc57b2149e26dcb9267a12c444c05d7d87e57ff5de58818f5ae01a", 6262212),
    "RSVD_input_new_combined_020610_perch_water_2914m.E100":
        ("2fa28d44f9a4484f1783af08c2b8c1810281baf12cbbde0daf3001b089887562", 6378),
    "SCH_010916_10DAYS.SCH": ("c756523173134f19d6adfeba0b1136952b19f30aeede1b82f907158396f11cf6", 238336),
    "SGFN_NEW_BASE_2TABLES.INCL": ("8ef8f59894f22685226de6306cdfd5dfa72ec3b22e12bae3750bb80b75764654", 2749),
    "SOF3_NEW_PESS_2TABLES.INCL": ("09329fa036d78b8d455492f48637c3d474b3b7674cdf3c227461f549debb9d62", 3677),
    "SWFN_NEW_PESS_C15_2TABLES.INCL": ("7e15226eb59f01fba00fdb8ce31bc7e6705e5b26743a046780f4a793ab729d09", 2654),
    "SWIRR_NW": ("7d2aaed7336fd7a0d05189710abe26d4849351edcab69eceb4e94e91564a30d4", 11705409),
    "UH-perm-corr-main-mod13": ("09f73fead62f5b97f2002f33a525a7241117286e2934e648b26fdcb173861b95", 1263),
    "UH-Upflank-NW-perm-corr": ("fe54a3f7f74a248f62f7e1549d60a0a3a4ab4e277068f03e91d68410bbea4d03", 2480),
    "VOLVE_2016.DATA": ("803fb22925fcee0f1ce8de08d59b6c6cbe653c3cd79c9a397026cb543a463025", 22671),
    "WELL_WSEG_TRACER_HK3_MA.SUMMARY": ("b7d77e53ac66ed34374377e2d866ec9234af73644ebc3d6a603dcf67e31a7c8b", 3689),
}

VOLVE_TERMS = "https://www.equinor.com/energy/volve-data-sharing"
VOLVE_LICENCE = "Equinor Open Data Licence (based on CC BY 4.0): share with credit, may not be sold"
VOLVE_CREDIT = ("Equinor and the former Volve licence partners (ExxonMobil Exploration & Production Norway AS, "
                "Bayerngas Norge AS)")
# the data village extract on the data library disk: path -> (sha256, size), 102 files, 845 MB
VOLVE_RAW_FILES = json.loads(Path(__file__).with_name("volve_raw.json").read_text())

DATASETS: tuple[Dataset, ...] = (
    Dataset(
        "opm-tests", "SPE1, SPE3, SPE9, SPE10 Model 2 and Norne decks (OPM opm-tests)", "git", "opm-tests",
        "ODbL (Open Database License)", "OPM, the Open Porous Media initiative: github.com/OPM/opm-tests",
        "https://github.com/OPM/opm-tests",
        "Eclipse decks for SPE1, SPE3, SPE9, SPE10 Model 2 and Norne; SPE3 and Norne with Eclipse's results, Norne "
        "with the 1997-2006 history of its Eclipse run (ECL.2014.2)",
        "TC-02 (each deck into a study and back), SPE3-ECL and NORNE-ECL (rebuilt and run against Eclipse), SPE10 "
        "(Model 2 run, reported), NORNE-HM, the Norne sample study; the deck tests (OPM_TESTS_DIR)",
        files=(File("opm-tests/spe1/SPE1CASE1.DATA", "c2fbc2d9e29af0c9abcc5d27ec1fcdf9543fc23fb945d481639a0eddd950266f", 0),
               File("opm-tests/spe3/SPE3CASE1.DATA", "f401847115d089d534fc40648545caf47605381f9e1e189467deebbf78602299", 0),
               File("opm-tests/spe3/eclipse-simulation/SPE3CASE1.SMSPEC",
                    "9129b904c52fc137fac140fed7561552c1671e6c332c0ef73d5695bc8a0b6f2a", 0),
               File("opm-tests/spe3/eclipse-simulation/SPE3CASE1.UNSMRY",
                    "9ded0f2f5fe3cfc766e9c27c3438cc0b4308661cd0338677a87797140c6e9be4", 0),
               File("opm-tests/spe9/SPE9.DATA", "702177718d151eafaf365f236c3b177660d05079096cc5f29ca785768f9d5fff", 0),
               File("opm-tests/spe10/SPE10-MOD02-01.DATA",
                    "fbe048eefa6ddc292cebc33c1fa5ef8b30890ef51a9a729fdc54084f6c5393b1", 0),
               File("opm-tests/spe10/include/SPE10-MOD02-PERM.inc",
                    "ac148dd8060c076a51ce8dc251f38bbd624a545cbab92a808f57dc19eb9077b6", 0),
               File("opm-tests/spe10/include/SPE10-MOD02-PORO.inc",
                    "5e0fe365b926eaef74bb1e6cf984b7f187678aee1db5976b1bf9fa80454ed5cc", 0),
               File("opm-tests/spe10/include/SPE10-MOD02-TOPS.inc",
                    "b788207cbeb9f83fba2f3a95eafb051d3d411f221366a7833b5a9c7501a349c6", 0),
               File("opm-tests/norne/NORNE_ATW2013.DATA",
                    "c9c3b9a027b9fe73df99b6ae354b1b2b1f0fb9e037befa794fafec7a840441a6", 0),
               File("opm-tests/norne/ECL.2014.2/NORNE_ATW2013.SMSPEC",
                    "01d93a726c6fa8d2f166f4c4c59a7b9e5e37249df872b4ded7eddaa9b7db70ea", 0),
               File("opm-tests/norne/ECL.2014.2/NORNE_ATW2013.UNSMRY",
                    "96aeaab7c4406af7a360a7bb3f3f9b378c27acaa4fe840de8926b5fbb3d246bf", 0)),
        git={"url": "https://github.com/OPM/opm-tests.git", "commit": "3cc7aa8e2aab749bdf48ab7d37afd63d471422c9",
             "sparse": ["spe1", "spe3", "spe9", "spe10", "norne"]},
        note="A sparse checkout of five folders at a fixed commit (about 580 MB with git's own files). SPE10's "
             "permeability and porosity are public domain (Christie and Blunt, SPE 72469)."),
    Dataset(
        "norne-history", "Norne monthly production and injection", "derived", "production/norne",
        "ODbL, like opm-tests (derived from it)", "OPM, the Open Porous Media initiative: github.com/OPM/opm-tests",
        "arsnt/samples/derived.py", "36 wells, 1997-11 to 2006-12: monthly volumes per well, the wells, their totals",
        "TC-06: production history through the data manager (testing/history_check.py)",
        derived=("production/norne/Norne monthly production.csv", "production/norne/wells.csv",
                 "production/norne/totals.csv"), needs=("opm-tests",)),
    Dataset(
        "volve", "Volve reservoir model (Eclipse deck)", "manual", "volve/eclipse", VOLVE_LICENCE, VOLVE_CREDIT,
        VOLVE_TERMS,
        "VOLVE_2016.DATA and the 32 files it includes: grid, properties, faults, PVT, SCAL, contacts, schedule",
        "TC-02 (the deck into a study and back), TC-08 (where the raw data stops)",
        files=tuple(File(f"volve/eclipse/{n}", s, z) for n, (s, z) in VOLVE_FILES.items()),
        note="From Equinor's share on Databricks (#271): Get instant access to the 'Volve Data Village' listing in "
             "your workspace's Marketplace, then: arsnt samples fetch volve --databricks <your Databricks CLI "
             "profile>. Or from a copy you have, the folder 'Reservoir_Model-Eclipse_model/Volve_sim_model_PPA-"
             "Eclipse Res Model' (or the zip 'Volve_Reservoir_Model-Eclipse_model.zip'): arsnt samples fetch volve "
             "--from <that folder or zip>. Keep Equinor's terms with it and credit Equinor and the partners."),
    Dataset(
        "volve-raw", "Volve raw data (data village extract)", "manual", "volve/raw", VOLVE_LICENCE, VOLVE_CREDIT,
        VOLVE_TERMS,
        "102 files: the daily production workbook, OpenWorks well picks, perforations, horizons and faults, the "
        "petrophysical LAS of four wells, EDM (wells and definitive surveys), a VSP and checkshots, the PUD, and "
        "Equinor's terms",
        "TC-04 (tops and logs), TC-05 (wells and surveys), TC-07 (files), TC-08 (the whole study from raw data), "
        "TC-09 (every type together)",
        files=tuple(File(f"volve/raw/{n}", s, z) for n, (s, z) in VOLVE_RAW_FILES.items()),
        note="From Equinor's share on Databricks (#271): Get instant access to the 'Volve Data Village' listing in "
             "your workspace's Marketplace, then: arsnt samples fetch volve-raw --databricks <your Databricks CLI "
             "profile> (845 MB). Or from a copy you have, those folders (Production_data, "
             "Geophysical_Interpretations, Well_logs_pr_WELL, Well_technical_data, Seismic/VSP, Reports) in one "
             "folder: arsnt samples fetch volve-raw --from <that folder>. Keep Equinor's terms with it and credit "
             "Equinor and the partners."),
)

BY_NAME = {d.name: d for d in DATASETS}
