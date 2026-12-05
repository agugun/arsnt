"""The sample data sets: where each comes from, its licence, its files and what it is for (#144).

ARSNT never redistributes these files: `arsnt samples fetch` downloads each from its original public source and checks
its sha256; what ARSNT made from them (typed workbooks, fitted parameters, tables, an engineer's plan) is rebuilt
locally by `arsnt samples derive` (arsnt/samples/derived.py). Paths are relative to the samples folder
(`arsnt samples where`), laid out as the data library the tests were developed on.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SODIR_NLOD = "NLOD (Norwegian Licence for Open Government Data)"
SODIR_NOTE = ("Sodir's factpages say wellbore documents may carry third-party rights: use them for testing, "
              "don't redistribute them.")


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


FACT = "https://factpages.sodir.no/pbl/wellbore_documents/"
PHOTO = "https://factpages.sodir.no/pbl/core_photo_jpgs/"
ZENODO = "https://zenodo.org/api/records/4351156/files/{}/content"
FORCE = "geo/force-2020"
LAS_RAW = f"{FORCE}/las/Force_2020_all_wells_train_test_blind_hidden_final"
TROLL_WELLS = ["31_2-1", "31_2-7", "31_2-8", "31_2-9", "31_2-10", "31_2-21 S"]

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

DATASETS: tuple[Dataset, ...] = (
    Dataset(
        "opm-tests", "SPE1, SPE9 and Norne decks (OPM opm-tests)", "git", "opm-tests",
        "ODbL (Open Database License)", "OPM, the Open Porous Media initiative: github.com/OPM/opm-tests",
        "https://github.com/OPM/opm-tests",
        "Eclipse decks for SPE1, SPE9 and Norne; Norne with the 1997-2006 history of its Eclipse run (ECL.2014.2)",
        "SPE9 reverse loop, geo static view, initialisation view, review loops, Norne history match; the deck tests "
        "(OPM_TESTS_DIR)",
        files=(File("opm-tests/spe1/SPE1CASE1.DATA", "c2fbc2d9e29af0c9abcc5d27ec1fcdf9543fc23fb945d481639a0eddd950266f", 0),
               File("opm-tests/spe9/SPE9.DATA", "702177718d151eafaf365f236c3b177660d05079096cc5f29ca785768f9d5fff", 0),
               File("opm-tests/norne/NORNE_ATW2013.DATA",
                    "c9c3b9a027b9fe73df99b6ae354b1b2b1f0fb9e037befa794fafec7a840441a6", 0),
               File("opm-tests/norne/ECL.2014.2/NORNE_ATW2013.SMSPEC",
                    "01d93a726c6fa8d2f166f4c4c59a7b9e5e37249df872b4ded7eddaa9b7db70ea", 0),
               File("opm-tests/norne/ECL.2014.2/NORNE_ATW2013.UNSMRY",
                    "96aeaab7c4406af7a360a7bb3f3f9b378c27acaa4fe840de8926b5fbb3d246bf", 0)),
        git={"url": "https://github.com/OPM/opm-tests.git", "commit": "3cc7aa8e2aab749bdf48ab7d37afd63d471422c9",
             "sparse": ["spe1", "spe9", "norne"]},
        note="A sparse checkout of three folders at a fixed commit (about 480 MB with git's own files)."),
    Dataset(
        "pvt-15-12-4", "PVT report, well 15/12-4 (oil, 1984)", "download", "pvt/sodir-15-12-4", SODIR_NLOD,
        "Norwegian Offshore Directorate (Sodir), FactPages", FACT + "438_04_15_12_4_PVT_Analysis.pdf",
        "Statoil Lab PVT analysis, FMT sample 4B: composition to C10+, CCE, differential liberation, viscosity, "
        "a single flash",
        "#57, #68: the fluid modeler on a real lab report",
        files=(File("pvt/sodir-15-12-4/438_04_15_12_4_PVT_Analysis.pdf",
                    "139fb70a3e7530ede463705b8ebcc1ffad7d41187669cb215739b5e234c86c3b", 267140,
                    FACT + "438_04_15_12_4_PVT_Analysis.pdf"),),
        derived=("pvt/sodir-15-12-4/PVT 15-12-4 FMT-4B.xlsx",), note=SODIR_NOTE),
    Dataset(
        "pvt-31-2-14", "PVT report, well 31/2-14 (Troll West oil)", "download", "pvt/sodir-31-2-14", SODIR_NLOD,
        "Norwegian Offshore Directorate (Sodir), FactPages", FACT + "106_02_31_2_14_PVT_Study.pdf",
        "GECO PVT study for A/S Norske Shell, recombined separator sample: composition, CCE, DL, viscosity, "
        "separator tests; no C10+ density",
        "#64: Troll West's fluid (testing/whole_study_check.py, the guided first study)",
        files=(File("pvt/sodir-31-2-14/106_02_31_2_14_PVT_Study.pdf",
                    "ef6d8a56325d1fa621f1303cddf2fa007b5e44c13dbe5cd3e7d9a92920e410da", 1154729,
                    FACT + "106_02_31_2_14_PVT_Study.pdf"),),
        derived=("pvt/sodir-31-2-14/PVT 31-2-14 as typed.xlsx", "pvt/sodir-31-2-14/PVT 31-2-14 C10+ SG by hand.xlsx"),
        note=SODIR_NOTE),
    Dataset(
        "pvt-15-9-11", "Reservoir fluid study, well 15/9-11 (gas condensate)", "download", "pvt/sodir-15-9-11",
        SODIR_NLOD, "Norwegian Offshore Directorate (Sodir), FactPages",
        FACT + "329_00_15_9_11_Reservoir_fluid_study.pdf",
        "Statoil gas condensate study: composition to C10+, constant mass expansion, constant volume depletion",
        "Not used yet: the fluid modeler is black oil only (gas condensates, #74)",
        files=(File("pvt/sodir-15-9-11/329_00_15_9_11_Reservoir_fluid_study.pdf",
                    "ec386effac9ecb08fd6436e229ace673d43c672c8074c52c46d0edbceb33a7be", 1598430,
                    FACT + "329_00_15_9_11_Reservoir_fluid_study.pdf"),),
        note=SODIR_NOTE),
    Dataset(
        "scal-31-2-5", "SCAL report, well 31/2-5 (Troll)", "download", "scal/sodir-31-2-5", SODIR_NLOD,
        "Norwegian Offshore Directorate (Sodir), FactPages", FACT + "210_15_Special_core_analysis_by_CORELAB.pdf",
        "Core Laboratories UK special core analysis: gas-oil and water-oil relative permeability on core plugs",
        "#58: SCAL as measured tables and as fitted Corey parameters (testing/scal_contacts_check.py, "
        "testing/whole_study_check.py)",
        files=(File("scal/sodir-31-2-5/210_15_Special_core_analysis_by_CORELAB.pdf",
                    "733f8ba05c324053fb070824c063868b4c54799e2e4ab6d285e5f6a10087e8ad", 1893288,
                    FACT + "210_15_Special_core_analysis_by_CORELAB.pdf"),),
        derived=("scal/sodir-31-2-5/SCAL 31-2-5 measured.xlsx", "scal/sodir-31-2-5/SCAL 31-2-5 Corey.xlsx"),
        note=SODIR_NOTE),
    Dataset(
        "scal-31-2-2", "SCAL report, wells 31/2-2 and 31/2-3 (Troll)", "download", "scal/sodir-31-2-2", SODIR_NLOD,
        "Norwegian Offshore Directorate (Sodir), FactPages", FACT + "227_05_31_2_2_Special_core_analysis.pdf",
        "Core Laboratories UK: gas-oil and water-oil relative permeability", "Not used yet",
        files=(File("scal/sodir-31-2-2/227_05_31_2_2_Special_core_analysis.pdf",
                    "bf661b37028cfa34fb492f29a9e254831fd3b6df81a7a0b4d46efeeac3a76d40", 2642254,
                    FACT + "227_05_31_2_2_Special_core_analysis.pdf"),),
        note=SODIR_NOTE),
    Dataset(
        "force-2020", "FORCE 2020 well logs and Sodir's formation tops", "download", FORCE,
        "NLOD 2.0 (the logs); CC BY 4.0 (the record)",
        "FORCE 2020 machine learning competition, Bormann et al., doi:10.5281/zenodo.4351156",
        "https://zenodo.org/records/4351156",
        "118 LAS files from Norwegian North Sea wells (GR, RHOB, NPHI, resistivity, sonic; positions per sample), "
        "and Sodir's formation and group tops for the same wells",
        "#59, #60: Troll West's six wells interpreted (PHIE, VSH, PERM) with their surveys and wellheads "
        "(testing/geo_inputs_check.py, well_inputs_check.py, whole_study_check.py)",
        files=(File(f"{FORCE}/LAS_files_Force_2020_all_wells_train_test_blind_hidden_final.zip",
                    "042ef1d473100dc12768cae7107a8cead071a394f137af3bc1ddaf8a5d1b8dda", 169785172,
                    ZENODO.format("LAS_files_Force_2020_all_wells_train_test_blind_hidden_final.zip")),
               File(f"{FORCE}/NPD_Lithostratigraphy_member_formations_all_wells.xlsx",
                    "2dd953073c459db341e6cf3243a9dbfa5a46b4bb567dddcaec2a1db4e5879518", 168501,
                    ZENODO.format("NPD_Lithostratigraphy_member_formations_all_wells.xlsx")),
               File(f"{FORCE}/NPD_Lithostratigraphy_groups_all_wells.xlsx",
                    "f0be5f3061aa0e63b8692f71264635ccb7d52cb148b00beaf7a59cd495c49025", 80797,
                    ZENODO.format("NPD_Lithostratigraphy_groups_all_wells.xlsx"))),
        unzip={f"{FORCE}/LAS_files_Force_2020_all_wells_train_test_blind_hidden_final.zip": f"{FORCE}/las"},
        derived=tuple(f"{FORCE}/troll-31-2-interpreted/{w}.las" for w in TROLL_WELLS)
        + (f"{FORCE}/troll-31-2-interpreted/surveys.csv", f"{FORCE}/troll-31-2-wells/wells.csv",
           f"{FORCE}/troll-31-2-wells/surveys_xyz.csv", f"{FORCE}/troll-31-2-wells/surveys_incazi.csv",
           f"{FORCE}/troll-31-2-wells/trajectory.csv")),
    Dataset(
        "troll-west-plan", "Troll West development plan (an engineer's plan, not data)", "derived",
        f"{FORCE}/troll-plan", "Made by ARSNT: GPL-3.0-or-later, like ARSNT", "ARSNT",
        "arsnt/samples/derived.py", "Two horizontal oil producers in Troll West's oil leg: surveys, perforations, "
        "controls from 2026", "#64: the wells that take Troll West's study to a deck that runs",
        derived=(f"{FORCE}/troll-plan/plan_wells.csv", f"{FORCE}/troll-plan/plan_surveys.csv",
                 f"{FORCE}/troll-plan/perforations.csv", f"{FORCE}/troll-plan/controls.csv")),
    Dataset(
        "norne-history", "Norne monthly production and injection", "derived", "production/norne",
        "ODbL, like opm-tests (derived from it)", "OPM, the Open Porous Media initiative: github.com/OPM/opm-tests",
        "arsnt/samples/derived.py", "36 wells, 1997-11 to 2006-12: monthly volumes per well, the wells, their totals",
        "#61: production history through the data manager (testing/history_check.py)",
        derived=("production/norne/Norne monthly production.csv", "production/norne/wells.csv",
                 "production/norne/totals.csv"), needs=("opm-tests",)),
    Dataset(
        "core-photos-31-2-5", "Core photos, well 31/2-5 (Troll)", "download", "files/core-photos-31-2-5", SODIR_NLOD,
        "Norwegian Offshore Directorate (Sodir), FactPages and FactMaps", "https://factpages.sodir.no",
        "Three scanned core photos of the Sognefjord interval, and the well's wellhead",
        "#62, #128: the file catalog, a file tied to its well (testing/file_data_check.py)",
        files=tuple(File(f"files/core-photos-31-2-5/{n}", s, z, PHOTO + n) for n, s, z in (
            ("210_07_1547-1549m.jpg", "01564dc4ee7a52a9bbe918de28cc1e63c3c6bf3ec9441e7c1396d7de36516438", 640881),
            ("210_15_1565-1567m.jpg", "6b33515dfe31476b6bd62dc4f72897f8d4dfb24a57c1ad9444df79a5cfded46d", 618830),
            ("210_28_1602-1604m.jpg", "c7fb005de661cc45e882c7c01930cd63a24f1a8859378fde7b1bef3dc1822f9b", 573535))),
        derived=("files/core-photos-31-2-5/wells.csv",)),
    Dataset(
        "usgs-seismic", "USGS seismic line 4, Open-File Report 99-449", "download", "files/usgs-of99-449",
        "Public domain (US Government work)", "U.S. Geological Survey, Open-File Report 99-449 (Nealon, Dillon, "
        "Twichell)", "https://pubs.usgs.gov/of/1999/of99-449/",
        "One processed 2D seismic line: 334 traces, 8000 samples at 0.5 ms, SEG-Y rev 0",
        "#62, #129: SEG-Y inspected and catalogued (testing/file_data_check.py)",
        files=(File("files/usgs-of99-449/line4pro.sgy", "f3c758441a1fc9477f17c6f3d188e938e8c5ecb914e45b9f181c26df24f020d2",
                    10771760, "https://pubs.usgs.gov/of/1999/of99-449/disc1/seg_y/line4pro.sgy"),)),
    Dataset(
        "troll-surfaces", "Troll West surfaces (IRAP and ZMAP)", "derived", "files/troll-surfaces",
        "Made by ARSNT from FORCE 2020's tops: NLOD 2.0", "ARSNT, from Sodir's tops in FORCE 2020",
        "arsnt/samples/derived.py", "Sognefjord and Fensfjord tops kriged on a 125 m grid, as IRAP and ZMAP ASCII",
        "#62: surfaces stored and catalogued (testing/file_data_check.py)",
        derived=tuple(f"files/troll-surfaces/troll_{s}.{e}" for s in ("sognefjord", "fensfjord")
                      for e in ("irap", "zmap")), needs=("force-2020",)),
    Dataset(
        "volve", "Volve reservoir model (Eclipse deck)", "manual", "volve/eclipse",
        "Equinor Open Data Licence (based on CC BY 4.0): credit required, may not be sold",
        "Equinor and the former Volve licence partners (ExxonMobil Exploration & Production Norway AS, Bayerngas "
        "Norge AS)", "https://www.equinor.com/energy/volve-data-sharing",
        "VOLVE_2016.DATA and the 32 files it includes: grid, properties, faults, PVT, SCAL, contacts, schedule",
        "#63, #92, #93: study input from a real field deck (testing/deck_study_check.py)",
        files=tuple(File(f"volve/eclipse/{n}", s, z) for n, (s, z) in VOLVE_FILES.items()),
        note="Equinor's Volve data village needs an account, so ARSNT can't download it. Get the folder "
             "'Reservoir_Model-Eclipse_model/Volve_sim_model_PPA-Eclipse Res Model' (or the zip "
             "'Volve_Reservoir_Model-Eclipse_model.zip'), then: arsnt samples fetch volve --from <that folder or "
             "zip>. Keep Equinor's terms with it and credit Equinor and the partners."),
)

BY_NAME = {d.name: d for d in DATASETS}
