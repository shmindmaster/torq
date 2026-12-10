#!/usr/bin/env python3
"""Deterministic synthetic MRO data for the Torq (seed 20261202).

Writes lab/data/*.json and *.csv plus SCENARIO.md. Dates are relative to `today`
(default: the real date) so "work order due in 3 days" stays true whenever you regenerate.

Run:  python -I generate.py [--out DIR] [--today YYYY-MM-DD]
"""
import argparse
import csv
import datetime as dt
import json
import os
import threading
import random

SEED = 20261202
HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "customer_profile.json"), encoding="utf-8") as _f:
    PROFILE = json.load(_f)  # fictional customer: assets, crews, people (single source of truth, see agent/profile.py)
STOREROOMS = [("BEDFORD", "CENTRAL"), ("BEDFORD", "SATELLITE"), ("NASHUA", "NASH-MAIN")]
SR_SITE = {sr: site for site, sr in STOREROOMS}

# itemnum, description, manufacturer, mpn, criticality, unit_cost, lead_time_days, supplier, uom, category
HERO_ITEMS = [
    ("BRG-6205", "Ball bearing 6205-2RS", "SKF", "6205-2RSH", "B", 14.20, 5, "Grainger", "EA", "Bearing"),
    ("SEAL-3300", "Mechanical seal, pump, 1.75in (critical)", "John Crane", "T21-1.750", "A", 640.00, 28, "John Crane Direct", "EA", "Seal"),
    ("BLT-B68", "V-belt B68", "Gates", "B68", "B", 22.00, 4, "Motion Industries", "EA", "Belt"),
    ("IMP-PMP-4X3", "Pump impeller 4x3-13 CF8M", "Goulds", "4X3-13-IMP", "B", 1850.00, 42, "Xylem Goulds", "EA", "Impeller"),
    ("BRG-6310", "Ball bearing 6310-2RS", "SKF", "6310-2RS1", "B", 38.00, 6, "Grainger", "EA", "Bearing"),
    ("BRG-6310-SKF", "SKF deep groove ball bearing 50x110x27 sealed", "SKF", "6310 2RS1", "B", 41.50, 9, "Applied Industrial", "EA", "Bearing"),
    ("PLC-1756-IB16", "PLC input card 16pt 24VDC", "Allen-Bradley", "1756-IB16", "A", 890.00, 21, "Rockwell Distributor", "EA", "PLC card"),
    ("VFD-ACS580-15", "VFD ACS580 15HP 480V", "ABB", "ACS580-01-033A-4", "B", 2400.00, 35, "ABB Drives", "EA", "VFD"),
    ("GSK-SPW-150", "Gasket spiral wound 1.5in 150#", "Flexitallic", "CG-1.5-150-316", "C", 8.50, 7, "Fastenal", "EA", "Gasket"),
    ("FLT-HYD-10M", "Hydraulic filter element 10 micron", "Parker", "937400", "B", 62.00, 10, "Parker Hannifin", "EA", "Filter"),
    ("VLV-BALL-2", "Ball valve 2in SS316 600#", "Apollo", "76-104-01", "B", 148.00, 12, "Applied Industrial", "EA", "Valve"),
    ("PLC-AI-8", "PLC analog input card legacy 8ch", "Allen-Bradley", "1769-IF8-L", "C", 410.00, 30, "Rockwell Distributor", "EA", "PLC card"),
    # the same sealed 6205 deep-groove bearing under four more material numbers: other makers, other MPN formats, other plants' naming habits
    ("BRG-6205-B", "SKF 6205 2RS1 deep groove ball bearing 25x52x15 sealed", "S.K.F.", "6205 2RS1", "B", 13.90, 6, "Applied Industrial", "EA", "Bearing"),
    ("BRG-6205-FAG", "FAG 6205 bearing deep groove", "FAG", "6205-2RSR", "B", 15.80, 12, "Motion Industries", "EA", "Bearing"),
    ("BRG-6205-NSK", "NSK ball bearing 25x52x15", "NSK Ltd.", "6205DDU", "B", 13.20, 10, "Grainger", "EA", "Bearing"),
    ("BRG-6205-GEN", "Bearing 25x52x15 2RS", "", "", "B", 12.00, 7, "Fastenal", "EA", "Bearing"),
]
HARMONIZE_ITEMS = {"BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK", "BRG-6205-GEN"}  # own random stream: the rest of the data stays as it was
FILLERS = [
    ("BRG-6204", "Ball bearing 6204-2RS", "SKF", "6204-2RSH", "B", (11, 13), 5, "Grainger", "Bearing"),
    ("BRG-6206", "Ball bearing 6206-2RS", "SKF", "6206-2RSH", "B", (15, 18), 5, "Grainger", "Bearing"),
    ("BRG-6305", "Ball bearing 6305-2RS", "SKF", "6305-2RSH", "B", (19, 24), 5, "Grainger", "Bearing"),
    ("BRG-22210", "Spherical roller bearing 22210 E", "SKF", "22210 E", "B", (88, 105), 14, "Applied Industrial", "Bearing"),
    ("SEAL-OIL-35", "Oil seal 35x52x7", "National", "TC-35527", "C", (3, 5), 4, "Fastenal", "Seal"),
    ("SEAL-3310", "Mechanical seal, pump, 2.0in", "John Crane", "T21-2.000", "A", (690, 740), 28, "John Crane Direct", "Seal"),
    ("GSK-RF-300", "Gasket ring flat 3in 300#", "Garlock", "3000-3-300", "C", (3, 5), 5, "Fastenal", "Gasket"),
    ("GSK-OR-KIT", "O-ring kit Buna 382pc", "Parker", "ORK-382N", "C", (40, 50), 6, "Parker Hannifin", "Gasket"),
    ("VFD-ACS580-5", "VFD ACS580 5HP 480V", "ABB", "ACS580-01-09A5-4", "B", (940, 1020), 30, "ABB Drives", "VFD"),
    ("VFD-PF525-10", "VFD PowerFlex 525 10HP", "Allen-Bradley", "25B-D017N104", "B", (1130, 1230), 30, "Rockwell Distributor", "VFD"),
    ("MTR-5HP-1800", "Motor 5HP 1800rpm TEFC 184T", "Baldor", "EM3615T", "B", (610, 670), 21, "Motion Industries", "Motor"),
    ("MTR-10HP-1800", "Motor 10HP 1800rpm TEFC 215T", "Baldor", "EM3774T", "B", (950, 1010), 21, "Motion Industries", "Motor"),
    ("MTR-1HP-1800", "Motor 1HP 1800rpm TEFC 143T", "WEG", "00118ET3E143T", "C", (170, 210), 14, "Motion Industries", "Motor"),
    ("IMP-PMP-3X2", "Pump impeller 3x2-10 CF8M", "Flowserve", "MK3-3X2-10-IMP", "B", (760, 820), 35, "Xylem Goulds", "Impeller"),
    ("VLV-CHK-2", "Check valve 2in swing", "Apollo", "61-104-01", "C", (90, 105), 10, "Applied Industrial", "Valve"),
    ("VLV-GATE-3", "Gate valve 3in 150# CS", "Crane", "465.5-3", "B", (360, 400), 14, "Applied Industrial", "Valve"),
    ("VLV-SOL-24", "Solenoid valve 24VDC 1/2in", "Festo", "VUVG-L14-M52-MT-G18-1P3", "B", (118, 132), 9, "Grainger", "Valve"),
    ("FLT-AIR-220", "Air filter element 220 CFM", "Donaldson", "P181064", "C", (36, 42), 5, "Grainger", "Filter"),
    ("FLT-OIL-LF", "Lube oil filter element", "Baldwin", "BT8328", "C", (16, 20), 4, "Fastenal", "Filter"),
    ("BLT-A42", "V-belt A42", "Gates", "A42", "C", (8, 11), 4, "Motion Industries", "Belt"),
    ("BLT-SYNC-8M", "Synchronous belt 8M-1200", "Gates", "8MGT-1200-30", "B", (70, 80), 7, "Motion Industries", "Belt"),
    ("PLC-1756-OB16", "PLC output card 16pt 24VDC", "Allen-Bradley", "1756-OB16E", "A", (740, 790), 21, "Rockwell Distributor", "PLC card"),
    ("PLC-1769-IQ16", "PLC input card compact 16pt", "Allen-Bradley", "1769-IQ16", "B", (270, 290), 14, "Rockwell Distributor", "PLC card"),
    ("PLC-PS-24", "PLC power supply 24VDC 5A", "Phoenix Contact", "2866763", "B", (200, 220), 10, "Digi-Key", "PLC card"),
    ("COUP-GRID-1060", "Coupling grid 1060T", "Falk", "1060T10", "B", (140, 152), 12, "Applied Industrial", "Coupling"),
    ("SNS-PROX-M18", "Proximity sensor M18 inductive", "Turck", "BI5-M18-AP6X", "C", (38, 45), 7, "Digi-Key", "Sensor"),
    ("FUS-30A", "Fuse 30A class J", "Bussmann", "JJS-30", "C", (11, 14), 5, "Grainger", "Electrical"),
    ("CON-3P-40A", "Contactor 3P 40A 24VDC coil", "Siemens", "3RT2026-1BB40", "B", (90, 102), 8, "Grainger", "Electrical"),
]
SHORT_FILLERS = {"BRG-6204": "SATELLITE", "FLT-AIR-220": "SATELLITE", "COUP-GRID-1060": "NASH-MAIN"}

# item -> storeroom -> (curbal, min, max, sstock, orderqty, idle_days or None)
HERO_BAL = {
    "BRG-6205":      {"CENTRAL": (18, 4, 20, 2, 6, None), "SATELLITE": (1, 4, 12, 2, 4, None), "NASH-MAIN": (6, 3, 10, 1, 4, None)},
    "SEAL-3300":     {"CENTRAL": (9, 2, 10, 1, 2, None), "SATELLITE": (1, 1, 4, 1, 2, None), "NASH-MAIN": (0, 2, 6, 1, 2, None)},
    "BLT-B68":       {"CENTRAL": (14, 4, 16, 2, 6, None), "SATELLITE": (8, 4, 12, 2, 4, None), "NASH-MAIN": (5, 3, 10, 1, 4, None)},
    "IMP-PMP-4X3":   {"CENTRAL": (0, 1, 3, 1, 1, None), "NASH-MAIN": (6, 0, 6, 0, 1, 780)},
    "BRG-6310":      {"CENTRAL": (10, 3, 12, 1, 4, None), "SATELLITE": (0, 2, 6, 1, 2, None)},
    "BRG-6310-SKF":  {"CENTRAL": (14, 2, 8, 1, 4, None), "NASH-MAIN": (3, 2, 6, 1, 2, None)},
    "PLC-1756-IB16": {"CENTRAL": (1, 1, 4, 1, 2, None), "NASH-MAIN": (0, 1, 3, 1, 2, None)},
    "VFD-ACS580-15": {"CENTRAL": (6, 1, 6, 1, 1, None), "SATELLITE": (0, 1, 4, 1, 1, None)},
    "GSK-SPW-150":   {"CENTRAL": (60, 20, 100, 10, 40, None), "SATELLITE": (3, 20, 80, 10, 40, None)},
    "FLT-HYD-10M":   {"CENTRAL": (12, 3, 12, 1, 6, None), "SATELLITE": (0, 3, 8, 2, 4, None)},
    "VLV-BALL-2":    {"CENTRAL": (5, 2, 8, 1, 2, None), "NASH-MAIN": (3, 1, 4, 1, 2, None)},
    "PLC-AI-8":      {"NASH-MAIN": (5, 0, 5, 0, 1, 820)},
    "BRG-6205-B":    {"CENTRAL": (4, 2, 8, 1, 4, None)},
    "BRG-6205-FAG":  {"CENTRAL": (3, 2, 8, 1, 4, None), "NASH-MAIN": (2, 1, 6, 1, 2, None)},
    "BRG-6205-NSK":  {"SATELLITE": (2, 2, 6, 1, 2, None)},
    "BRG-6205-GEN":  {"NASH-MAIN": (3, 1, 6, 1, 2, None)},
}
# (wonum, site, status, due_in_days, priority, asset, description, [(item, storeroom, qty)])
HERO_WOS = [
    ("WO-10231", "BEDFORD", "APPR", 3, 1, "D-110", "D-110 Resin Dryer blower motor, drive-end bearing running hot, replace bearing", [("BRG-6205", "SATELLITE", 4)]),
    ("WO-10198", "BEDFORD", "APPR", 9, 2, "CV-14", "CV-14 Bagging Conveyor gearmotor quarterly PM, replace bearing", [("BRG-6205", "CENTRAL", 2)]),
    ("WO-20418", "NASHUA", "APPR", 2, 1, "P-207A", "P-207A mechanical seal leak, replace seal, planned outage Thu", [("SEAL-3300", "NASH-MAIN", 2)]),
    ("WO-10240", "BEDFORD", "APPR", 12, 2, "P-118", "P-118 Resin Transfer Pump scheduled seal change", [("SEAL-3300", "CENTRAL", 1)]),
    ("WO-10305", "BEDFORD", "APPR", 6, 2, "CV-14", "CV-14 Bagging Conveyor drive belt change", [("BLT-B68", "SATELLITE", 4)]),
    ("WO-10306", "BEDFORD", "APPR", 11, 3, "CV-15", "CV-15 Drum Filling Conveyor drive belt change", [("BLT-B68", "SATELLITE", 3)]),
    ("WO-10377", "BEDFORD", "APPR", 5, 2, "P-121", "P-121 Solvent Recovery Pump rebuild, replace impeller", [("IMP-PMP-4X3", "CENTRAL", 1)]),
    ("WO-20455", "NASHUA", "APPR", 10, 2, "R-3", "R-3 Reactor Control PLC Rack, replace failed digital input card, loop check after", [("PLC-1756-IB16", "NASH-MAIN", 3)]),
    ("WO-10412", "BEDFORD", "APPR", 4, 2, "CT-4", "CT-4 Cooling Tower Fan Drives, install VFDs before turnaround", [("VFD-ACS580-15", "SATELLITE", 3)]),
    ("WO-10450", "BEDFORD", "APPR", 5, 2, "HPU-9", "HPU-9 Press Hydraulic Power Unit, return filter change", [("FLT-HYD-10M", "SATELLITE", 2)]),
]
# A working week's worth of further situations (explicit tables, no random draws, so the rest of the data stays as it was):
# stock short at one storeroom while CENTRAL is healthy -> transfers
WEEK_SHORT = {"BRG-6206": "SATELLITE", "VLV-SOL-24": "SATELLITE", "BLT-SYNC-8M": "SATELLITE", "CON-3P-40A": "NASH-MAIN",
              "MTR-5HP-1800": "SATELLITE", "SNS-PROX-M18": "NASH-MAIN"}
# short everywhere with a long lead time -> requisitions (criticality A items need a buyer and a manager)
WEEK_BUY = {"PLC-1756-OB16": "NASH-MAIN", "SEAL-3310": "CENTRAL", "MTR-10HP-1800": "SATELLITE"}
# idle stock: (storeroom, balance, idle days); BRG-22210 is wanted elsewhere (redeploy), the others only get an E&O review
WEEK_EO = {"IMP-PMP-3X2": ("NASH-MAIN", 4, 640), "VLV-GATE-3": ("CENTRAL", 3, 700), "BRG-22210": ("NASH-MAIN", 3, 760)}
WEEK_WOS = [
    ("WO-20431", "NASHUA", "APPR", 6, 2, "P-310", "P-310 Adhesive Metering Pump, replace worn 6206 bearings", [("BRG-6206", "NASH-MAIN", 2)]),
    ("WO-10468", "BEDFORD", "APPR", 3, 1, "K-301", "K-301 Instrument Air Compressor, replace fan motor, trips on high temperature", [("MTR-5HP-1800", "SATELLITE", 1)]),
    ("WO-20470", "NASHUA", "APPR", 4, 1, "R-3", "R-3 Reactor Control PLC Rack, add spare output card for batch sequencer", [("PLC-1756-OB16", "NASH-MAIN", 1)]),
    ("WO-10473", "BEDFORD", "APPR", 7, 2, "AG-12", "AG-12 Kettle Agitator Gearbox, change seal and oil", [("SEAL-3310", "CENTRAL", 1)]),
    ("WO-10479", "BEDFORD", "APPR", 8, 2, "D-110", "D-110 Resin Dryer, replace motor on discharge screw", [("MTR-10HP-1800", "SATELLITE", 1)]),
    ("WO-10484", "BEDFORD", "APPR", 9, 3, "CV-15", "CV-15 Drum Filling Conveyor, replace sync drive belt", [("BLT-SYNC-8M", "SATELLITE", 1)]),
    ("WO-20488", "NASHUA", "APPR", 5, 2, "F-22", "F-22 Thermal Oxidizer Fan, change 3-pole contactor on starter", [("CON-3P-40A", "NASH-MAIN", 1)]),
    ("WO-10496", "BEDFORD", "APPR", 6, 2, "CV-14", "CV-14 Bagging Conveyor, replace zero-speed proximity sensor", [("VLV-SOL-24", "SATELLITE", 1)]),
    ("WO-20499", "NASHUA", "APPR", 5, 2, "F-22", "F-22 Thermal Oxidizer Fan, replace bearing set", [("BRG-22210", "CENTRAL", 1)]),
]

# itemnum -> (legacy_description as keyed by plant staff, cleansed noun-modifier description, UNSPSC class (illustrative, class level),
#             equipment, asset_criticality, lifecycle, successor_mpn)
# `description` in items.json is the LEGACY text (what sits in Maximo/SAP today); `cleansed_description` is the noun-modifier target.
ENRICH = {
    "BRG-6205": ("BRG 6205 2RS SKF FEED PUMP", "BEARING, BALL, DEEP GROOVE; 25X52X15MM; 2RS SEALED", "31171500", "Resin dryer D-110 blower motor end", "high", "ACTIVE", ""),
    "SEAL-3300": ("SEAL MECH JC T21 1.75 (CRITICAL) P207A", "SEAL, MECHANICAL, ELASTOMER BELLOWS; 1.750IN SHAFT; TYPE 21; CARBON/CERAMIC", "31181700", "Reactor feed pump P-207A", "critical", "ACTIVE", ""),
    "BLT-B68": ("V BELT B68 GATES", "BELT, V, CLASSICAL; B68; 71IN", "31151500", "Bagging conveyor CV-14 and drum filling conveyor CV-15 drive", "medium", "ACTIVE", ""),
    "IMP-PMP-4X3": ("IMPELLER 4X3-13 CF8M GOULDS 3196", "IMPELLER, PUMP, CLOSED; 4X3-13; CF8M", "40151600", "Solvent recovery pump P-121", "medium", "ACTIVE", ""),
    "BRG-6310": ("BRG 6310-2RS", "BEARING, BALL, DEEP GROOVE; 50X110X27MM; 2RS1 SEALED", "31171500", "Blender gearbox GBX-044", "medium", "ACTIVE", ""),
    "BRG-6310-SKF": ("SKF DEEP GROOVE BALL BEARING 50X110X27 SEALED", "BEARING, BALL, DEEP GROOVE; 50X110X27MM; 2RS1 SEALED", "31171500", "Blender gearbox GBX-044", "medium", "ACTIVE", ""),
    "PLC-1756-IB16": ("ALLEN BRADLEY 1756 IB16 INPUT MOD", "MODULE, PLC INPUT, DIGITAL; 16PT 10-31VDC; CONTROLLOGIX 1756-IB16", "32101600", "Batch reactor control rack R-3", "critical", "ACTIVE", ""),
    "VFD-ACS580-15": ("ABB VFD 15HP 480V ACS580", "DRIVE, VARIABLE FREQUENCY; 15HP 480V 3PH; ACS580-01-033A-4", "39121000", "Cooling tower fans", "medium", "ACTIVE", ""),
    "GSK-SPW-150": ("GASKET SPIRAL 1.5 150# 316", "GASKET, SPIRAL WOUND; 1.5IN 150LB; 316SS/GRAPHITE", "31181500", "Piping flanges (general)", "low", "ACTIVE", ""),
    "FLT-HYD-10M": ("HYD FILTER ELEMENT 10U PARKER", "FILTER ELEMENT, HYDRAULIC; 10 MICRON; PARKER 937400", "40161500", "Press hydraulic power unit HPU-9", "medium", "ACTIVE", ""),
    "VLV-BALL-2": ("BALL VLV 2IN SS 600#", "VALVE, BALL, FULL PORT; 2IN 600LB; 316SS", "40141600", "Solvent transfer line", "medium", "ACTIVE", ""),
    "PLC-AI-8": ("AB 1769 IF8 L ANALOG IN OLD", "MODULE, PLC INPUT, ANALOG; 8CH; COMPACTLOGIX 1769-IF8-L", "32101600", "Legacy packaging line (retired 2024)", "low", "DISCONTINUED", "1769-IF8"),
    "BRG-6205-B": ("SKF 6205 2RS1 DEEP GROOVE BALL BEARING 25X52X15 SEALED", "BEARING, BALL, DEEP GROOVE; 25X52X15MM; 2RS SEALED", "31171500", "Resin dryer D-110 blower motor end", "high", "ACTIVE", ""),
    "BRG-6205-FAG": ("FAG 6205 BEARING DEEP GROOVE", "BEARING, BALL, DEEP GROOVE; 25X52X15MM; 2RS SEALED", "31171500", "Instrument air compressor K-301 cooling fan", "medium", "ACTIVE", ""),
    "BRG-6205-NSK": ("NSK BALL BEARING 25X52X15", "BEARING, BALL, DEEP GROOVE; 25X52X15MM; 2RS SEALED", "31171500", "Conveyor idler", "medium", "ACTIVE", ""),
    "BRG-6205-GEN": ("BEARING 25X52X15 2RS", "BEARING, BALL, DEEP GROOVE; 25X52X15MM; 2RS SEALED", "31171500", "Maintenance shop stock", "medium", "ACTIVE", ""),
    "BRG-6204": ("BEARING 6204 2RS", "BEARING, BALL, DEEP GROOVE; 20X47X14MM; 2RS SEALED", "31171500", "Kettle agitator AG-12", "medium", "ACTIVE", ""),
    "BRG-6206": ("6206-2RS BRG SKF", "BEARING, BALL, DEEP GROOVE; 30X62X16MM; 2RS SEALED", "31171500", "Instrument air compressor K-301 cooling fan", "medium", "ACTIVE", ""),
    "BRG-6305": ("BRG 6305 2RS", "BEARING, BALL, DEEP GROOVE; 25X62X17MM; 2RS SEALED", "31171500", "Conveyor idler", "low", "ACTIVE", ""),
    "BRG-22210": ("SPHERICAL ROLLER BRG 22210E", "BEARING, ROLLER, SPHERICAL; 50X90X23MM; E DESIGN", "31171500", "Dryer drum support", "high", "ACTIVE", ""),
    "SEAL-OIL-35": ("OIL SEAL 35X52X7 NATL", "SEAL, OIL, ROTARY LIP; 35X52X7MM; NITRILE", "31181700", "Gearbox (general)", "low", "ACTIVE", ""),
    "SEAL-3310": ("MECH SEAL JC T21 2.0 PUMP", "SEAL, MECHANICAL, ELASTOMER BELLOWS; 2.000IN SHAFT; TYPE 21; CARBON/CERAMIC", "31181700", "Resin transfer pump P-118", "critical", "ACTIVE", ""),
    "GSK-RF-300": ("GASKET RF 3 300#", "GASKET, FLAT RING; 3IN 300LB; RAISED FACE; NONASBESTOS", "31181500", "Piping flanges (general)", "low", "ACTIVE", ""),
    "GSK-OR-KIT": ("O RING KIT BUNA 382", "KIT, O-RING; BUNA-N; 382 PIECES; METRIC", "31181500", "Maintenance shop kit", "low", "ACTIVE", ""),
    "VFD-ACS580-5": ("ABB ACS580 5HP", "DRIVE, VARIABLE FREQUENCY; 5HP 480V 3PH; ACS580-01-09A5-4", "39121000", "Ventilation fans", "medium", "ACTIVE", ""),
    "VFD-PF525-10": ("POWERFLEX 525 10HP AB", "DRIVE, VARIABLE FREQUENCY; 10HP 480V 3PH; POWERFLEX 525", "39121000", "Resin dryer D-110 discharge screw", "medium", "DISCONTINUED", "25C-D017N104"),
    "MTR-5HP-1800": ("MOTOR 5HP 1800 184T TEFC BALDOR", "MOTOR, AC INDUCTION; 5HP 1800RPM; 184T FRAME; TEFC", "26101100", "Adhesive metering pump P-310", "medium", "ACTIVE", ""),
    "MTR-10HP-1800": ("MOTOR 10HP 215T TEFC", "MOTOR, AC INDUCTION; 10HP 1800RPM; 215T FRAME; TEFC", "26101100", "Blower BLW-002", "medium", "ACTIVE", ""),
    "MTR-1HP-1800": ("WEG 1HP MOTOR 143T", "MOTOR, AC INDUCTION; 1HP 1800RPM; 143T FRAME; TEFC", "26101100", "Small auxiliary drives", "low", "ACTIVE", ""),
    "IMP-PMP-3X2": ("IMPELLER 3X2-10 DURCO CF8M", "IMPELLER, PUMP, CLOSED; 3X2-10; CF8M", "40151600", "Resin transfer pump P-118", "medium", "ACTIVE", ""),
    "VLV-CHK-2": ("CHECK VLV 2 SWING APOLLO", "VALVE, CHECK, SWING; 2IN 150LB; CARBON STEEL", "40141600", "Pump discharge lines", "medium", "ACTIVE", ""),
    "VLV-GATE-3": ("GATE VALVE 3IN 150 CS CRANE", "VALVE, GATE, OS&Y; 3IN 150LB; CARBON STEEL", "40141600", "Utility headers", "low", "ACTIVE", ""),
    "VLV-SOL-24": ("SOL VALVE 24VDC 1/2 FESTO", "VALVE, SOLENOID, PNEUMATIC 5/2; 24VDC; G1/8", "40141600", "Packing line actuators", "medium", "ACTIVE", ""),
    "FLT-AIR-220": ("AIR FILTER ELEMENT 220CFM", "FILTER ELEMENT, AIR; 220 CFM; DONALDSON P181064", "40161500", "Compressor CMP-001", "medium", "ACTIVE", ""),
    "FLT-OIL-LF": ("LUBE OIL FILTER BALDWIN", "FILTER ELEMENT, LUBE OIL; SPIN-ON; BALDWIN BT8328", "40161500", "Compressor CMP-001", "low", "ACTIVE", ""),
    "BLT-A42": ("V-BELT A42", "BELT, V, CLASSICAL; A42; 44IN", "31151500", "Fans (general)", "low", "ACTIVE", ""),
    "BLT-SYNC-8M": ("SYNC BELT 8M 1200 30MM GATES", "BELT, TIMING, POWERGRIP GT; 8MGT-1200; 30MM WIDE", "31151500", "Mixer drive MX-007", "medium", "ACTIVE", ""),
    "PLC-1756-OB16": ("ALLEN-BRADLEY 1756-OB16E OUTPUT", "MODULE, PLC OUTPUT, DIGITAL; 16PT 10-31VDC; CONTROLLOGIX 1756-OB16E", "32101600", "Batch reactor control rack R-3", "critical", "ACTIVE", ""),
    "PLC-1769-IQ16": ("AB 1769-IQ16 INPUT", "MODULE, PLC INPUT, DIGITAL; 16PT 24VDC; COMPACTLOGIX 1769-IQ16", "32101600", "Packaging line PLC", "medium", "ACTIVE", ""),
    "PLC-PS-24": ("PHOENIX PWR SUPPLY 24V 5A", "POWER SUPPLY, DC; 24VDC 5A; QUINT 2866763", "39121000", "Control cabinets", "medium", "ACTIVE", ""),
    "COUP-GRID-1060": ("FALK GRID COUPLING 1060T", "COUPLING, GRID, STEELFLEX; 1060T10", "31171500", "Blower BLW-002", "medium", "ACTIVE", ""),
    "SNS-PROX-M18": ("PROX SENSOR M18 TURCK", "SENSOR, PROXIMITY, INDUCTIVE; M18; PNP NO; 5MM", "41110000", "Conveyor sensors", "low", "ACTIVE", ""),
    "FUS-30A": ("FUSE 30A CLASS J BUSS", "FUSE, CLASS J; 30A 600VAC; TIME DELAY", "39121000", "MCC (general)", "low", "ACTIVE", ""),
    "CON-3P-40A": ("SIEMENS CONTACTOR 3P 40A 24VDC", "CONTACTOR, 3 POLE; 40A; 24VDC COIL", "39121000", "MCC (general)", "medium", "ACTIVE", ""),
}


def _wo(wonum, site, status, desc, priority, asset, due, mats):
    crews = PROFILE["crews"][site]
    n = sum(map(ord, wonum))
    return {"wonum": wonum, "site": site, "status": status, "description": desc, "priority": priority, "asset": asset, "crew": crews[n % len(crews)],
            "due_date": str(due), "materials": [{"itemnum": i, "storeroom": s, "qty": q, "directreq": False} for i, s, q in mats]}


def build(today=None, episode=None):
    """today: the as-of day the data is generated for; defaults to LAB_TODAY (the same override agent/config.py honours), else the real date."""
    today = today or (dt.date.fromisoformat(os.environ["LAB_TODAY"]) if os.environ.get("LAB_TODAY") else dt.date.today())
    rnd = random.Random(SEED)
    rnd_h = random.Random(SEED + 1)
    items, bal = [], {}

    def add_item(t, cost=None):
        itemnum, desc, mfr, mpn, crit, c, lead, sup, *rest = t
        uom, cat = ("EA", rest[0]) if len(rest) == 1 else (rest[0], rest[1])
        if cost is None:
            cost = c if not isinstance(c, tuple) else round(rnd.uniform(*c), 2)
        items.append({"itemnum": itemnum, "description": desc, "manufacturer": mfr, "mpn": mpn,
                      "criticality": crit, "unit_cost": cost, "lead_time_days": lead,
                      "supplier": sup, "uom": uom, "category": cat})
    for t in HERO_ITEMS:
        add_item(t)
    for t in FILLERS:
        add_item(t)
    for it in items:
        legacy, clean, unspsc, equip, acrit, life, succ = ENRICH[it["itemnum"]]
        it.update(cleansed_description=clean, description=legacy, unspsc=unspsc, equipment=equip, asset_criticality=acrit,
                  lifecycle=life, successor_mpn=succ)

    for it in items:
        n = it["itemnum"]
        if n in HERO_BAL:
            for sr, (cur, mn, mx, ss, oq, idle) in HERO_BAL[n].items():
                bal[(n, sr)] = dict(curbal=cur, minlevel=mn, maxlevel=mx, sstock=ss, orderqty=oq, idle=idle)
            continue
        for site, sr in STOREROOMS:
            if sr != "CENTRAL" and rnd.random() > 0.78:
                continue
            mn = rnd.randint(2, 6)
            bal[(n, sr)] = dict(curbal=rnd.randint(mn + 1, mn + 8), minlevel=mn, maxlevel=mn + rnd.randint(6, 14),
                                sstock=max(1, mn // 2), orderqty=max(2, mn), idle=None)

    # filler work orders reserving a little stock
    wos = []
    for t in HERO_WOS:
        wonum, site, status, due, pr, asset, desc, mats = t
        wos.append(_wo(wonum, site, status, desc, pr, asset, today + dt.timedelta(days=due), mats))
    cand = [k for k in sorted(bal) if k[0] not in HERO_BAL and k[0] not in SHORT_FILLERS]
    for n in range(14):
        k = rnd.choice(cand)
        site = SR_SITE[k[1]]
        status = rnd.choice(["APPR", "APPR", "WSCH", "INPRG"])
        pm, pr, ast, due, qty = rnd.randint(100, 999), rnd.randint(2, 3), rnd.randint(100, 499), rnd.randint(5, 40), rnd.randint(1, 2)  # same draws as before, in the same order
        tags = [a for a in PROFILE["assets"] if a["site"] == site]
        a = tags[ast % len(tags)]
        wos.append(_wo(f"WO-{10500 + n if site == 'BEDFORD' else 20500 + n}", site, status, f"{a['tag']} {a['description']} PM-{pm}: scheduled inspection and wear-part change", pr,
                       a["tag"], today + dt.timedelta(days=due), [(k[0], k[1], qty)]))
    reserved = {}
    for w in wos:
        for m in w["materials"]:
            reserved[(m["itemnum"], m["storeroom"])] = reserved.get((m["itemnum"], m["storeroom"]), 0) + m["qty"]
    for k, b in bal.items():  # keep fillers healthy after reservations
        if k[0] in HERO_BAL:
            continue
        b["curbal"] = max(b["curbal"], reserved.get(k, 0) + b["minlevel"] + rnd.randint(0, 3))
        b["maxlevel"] = max(b["maxlevel"], b["curbal"] - reserved.get(k, 0) + 1)
    for n, sr in SHORT_FILLERS.items():  # three mild shortages with a healthy CENTRAL
        b = bal.setdefault((n, sr), dict(curbal=0, minlevel=3, maxlevel=10, sstock=2, orderqty=4, idle=None))
        b["curbal"], b["sstock"] = rnd.choice([0, 1]), 2
        b["minlevel"] = max(b["minlevel"], 3)
        c = bal[(n, "CENTRAL")]
        c["curbal"] = c["minlevel"] + 9
        c["maxlevel"] = max(c["maxlevel"], c["curbal"] + 2)

    for n, sr in WEEK_SHORT.items():  # explicit shortages, healthy CENTRAL
        b = bal.setdefault((n, sr), dict(curbal=0, minlevel=3, maxlevel=10, sstock=2, orderqty=4, idle=None))
        b.update(curbal=0, sstock=2, minlevel=max(b["minlevel"], 3))
        c = bal[(n, "CENTRAL")]
        c["curbal"] = c["minlevel"] + 9
        c["maxlevel"] = max(c["maxlevel"], c["curbal"] + 2)
    for n, sr in WEEK_BUY.items():  # short at the WO storeroom and nowhere with surplus: the agent should buy
        for _site, s_ in STOREROOMS:
            b = bal.setdefault((n, s_), dict(curbal=0, minlevel=2, maxlevel=6, sstock=1, orderqty=2, idle=None))
            b.update(curbal=0 if s_ == sr else min(b["curbal"], b["minlevel"]), minlevel=max(b["minlevel"], 2), sstock=max(1, b["sstock"]))
    for n, (sr, cur, idle) in WEEK_EO.items():
        b = bal.setdefault((n, sr), dict(curbal=cur, minlevel=0, maxlevel=cur, sstock=0, orderqty=1, idle=idle))
        b.update(curbal=cur, minlevel=0, sstock=0, maxlevel=cur, idle=idle)
        if n == "BRG-22210":
            bal[(n, "CENTRAL")].update(curbal=0, minlevel=1, sstock=1)  # the redeploy target
    for t in WEEK_WOS:
        wos.append(_wo(t[0], t[1], t[2], t[6], t[4], t[5], today + dt.timedelta(days=t[3]), t[7]))

    # consumption: 12 full months before the current month
    months = []
    y, m = today.year, today.month
    for _ in range(12):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        months.append(f"{y}-{m:02d}")
    months.reverse()
    cons, last_issue = [], {}
    for k in sorted(bal):
        b = bal[k]
        mean = max(0.3, b["minlevel"] / 3.0)
        idle = b["idle"]
        last = None
        r = rnd_h if k[0] in HARMONIZE_ITEMS else rnd
        for ym in months:
            q = 0 if idle else max(0, int(round(r.gauss(mean, mean * 0.6))))
            cons.append({"itemnum": k[0], "site": SR_SITE[k[1]], "storeroom": k[1], "month": ym, "qty": q})
            if q > 0:
                yy, mm = map(int, ym.split("-"))
                last = dt.date(yy, mm, r.randint(2, 27))
        last_issue[k] = (today - dt.timedelta(days=idle)) if idle else (last or today - dt.timedelta(days=r.randint(30, 90)))

    if episode == "E11":
        # The valuation episode ships from Pasadena. Leave the reverse E&O scenario in the default seed.
        item = "IMP-PMP-4X3"
        bal[(item, "CENTRAL")].update(curbal=6, minlevel=1, maxlevel=8, sstock=1)
        bal[(item, "NASH-MAIN")].update(curbal=0, minlevel=1, maxlevel=6, sstock=1)
        last_issue[(item, "NASH-MAIN")] = today - dt.timedelta(days=30)
        wos = [w for w in wos if w["wonum"] != "WO-10377"]
        wos.append(_wo("WO-20429", "NASHUA", "APPR", "P-207A overhaul: replace worn impeller", 2, "P-207A",
                       today + dt.timedelta(days=3), [(item, "NASH-MAIN", 1)]))

    balances = []
    for (n, sr), b in sorted(bal.items()):
        balances.append({"itemnum": n, "site": SR_SITE[sr], "storeroom": sr, "bin": f"{sr[0]}-{(sum(map(ord, n)) % 40) + 1:02d}",
                         "curbal": b["curbal"], "minlevel": b["minlevel"], "maxlevel": b["maxlevel"], "sstock": b["sstock"],
                         "orderqty": b["orderqty"], "last_issue_date": str(last_issue[(n, sr)])})

    in_transit = [{"invusenum": "TR-9001", "itemnum": "FLT-HYD-10M", "from_site": "BEDFORD", "from_storeroom": "CENTRAL",
                   "to_site": "BEDFORD", "to_storeroom": "SATELLITE", "qty": 6, "eta": str(today + dt.timedelta(days=1)),
                   "status": "SHIPPED"}]

    with open(os.path.join(HERE, "..", "config", "mapping.json"), encoding="utf-8") as fh:
        mapping = json.load(fh)
    sr_map = {s["storeroom"]: s for s in mapping["storerooms"]}
    intransit_in = {(t["itemnum"], t["to_storeroom"]): t["qty"] for t in in_transit}
    sap_stock = []
    for b in balances:
        s = sr_map[b["storeroom"]]
        qty = b["curbal"] + intransit_in.get((b["itemnum"], b["storeroom"]), 0)  # SAP posted the 311 at shipment
        if (b["itemnum"], b["storeroom"]) == ("VLV-BALL-2", "CENTRAL"):
            qty = 3  # planted reconciliation drift: Maximo says 5
        sap_stock.append({"material": b["itemnum"], "plant": s["plant"], "sloc": s["sloc"], "qty": qty, "uom": "EA"})
    kpis = compute_kpis(today, items, balances, wos, in_transit)
    return {"meta": {"seed": SEED, "as_of": str(today), "items": len(items)}, "kpis": kpis, "items": items, "balances": balances,
            "consumption": cons, "workorders": wos, "in_transit": in_transit, "sap_stock": sap_stock}

def _norm(x):
    return "".join(c for c in x.lower() if c.isalnum())


def compute_kpis(today, items, balances, wos, in_transit):
    """Every number is derived from the generated rows (no constants), so console and SCENARIO.md cannot drift from the data."""
    cost = {i["itemnum"]: i["unit_cost"] for i in items}
    meta = {i["itemnum"]: i for i in items}
    bal = {(b["itemnum"], b["storeroom"]): b for b in balances}
    active = ("APPR", "WMATL", "WSCH", "INPRG")
    reserved = {}
    for w in wos:
        if w["status"] in active:
            for m in w["materials"]:
                reserved[(m["itemnum"], m["storeroom"])] = reserved.get((m["itemnum"], m["storeroom"]), 0) + m["qty"]
    carry = 0.25  # industry benchmark: 25% annual carrying cost
    total_value = round(sum(b["curbal"] * cost[b["itemnum"]] for b in balances), 2)

    # scene 1: duplicates = same manufacturer + normalised MPN under different item numbers
    groups = {}
    for i in items:
        groups.setdefault((_norm(i["manufacturer"]), _norm(i["mpn"])), []).append(i["itemnum"])
    dups = [g for g in groups.values() if len(g) > 1]
    freed_dup, dup_rows = 0.0, []
    for g in dups:
        for sr in sorted({k[1] for k in bal if k[0] in g}):
            rec = [bal[(n, sr)] for n in g if (n, sr) in bal]
            stock = sum(b["curbal"] for b in rec)
            keep_max = max(b["maxlevel"] for b in rec)
            excess = max(0, stock - keep_max)
            uc = max(cost[n] for n in g)
            freed_dup += excess * uc
            if excess:
                dup_rows.append({"items": g, "storeroom": sr, "combined_stock": stock, "merged_max": keep_max, "excess_units": excess,
                                 "value_usd": round(excess * uc, 2)})
    # scene 2: a storeroom is short when available (stock - reserved by active work orders) is below safety stock.
    # Restore target = max(reorder point, safety stock). Move from storerooms holding surplus above their own reorder point, else buy.
    at_risk, moves, buys, covered = [], [], [], []
    inbound = {(t["itemnum"], t["to_storeroom"]): t["qty"] for t in in_transit}
    for k in sorted(bal):
        b = bal[k]
        avail = b["curbal"] - reserved.get(k, 0)
        if avail >= b["sstock"]:
            continue
        need = max(b["minlevel"], b["sstock"]) - avail
        wo = next((w for w in wos if w["status"] in active and any((m["itemnum"], m["storeroom"]) == k for m in w["materials"])), None)
        c = cost[k[0]]
        lead = meta[k[0]]["lead_time_days"]
        row = {"item": k[0], "storeroom": k[1], "available": avail, "safety_stock": b["sstock"], "units": need, "criticality": meta[k[0]]["criticality"],
               "wonum": wo["wonum"] if wo else None, "asset": wo["asset"] if wo else None,
               "due_in_days": (dt.date.fromisoformat(wo["due_date"]) - today).days if wo else None, "supplier_lead_days": lead}
        at_risk.append(row)
        if inbound.get(k, 0) + avail >= b["sstock"]:
            covered.append({**row, "action": "covered_by_in_transit"})
            continue
        donors = [(j[1], bal[j]["curbal"] - reserved.get(j, 0) - bal[j]["minlevel"]) for j in bal
                  if j[0] == k[0] and j[1] != k[1] and bal[j]["curbal"] - reserved.get(j, 0) - bal[j]["minlevel"] > 0]
        if sum(q for _s, q in donors) >= need:
            moves.append({**row, "action": "move", "purchase_avoided_usd": round(need * c, 2), "lead_days_avoided": lead - 1,
                          "supplier_misses_due_date": bool(wo) and lead > row["due_in_days"], "donors": [s for s, _q in donors]})
        else:
            buys.append({**row, "action": "buy", "po_value_usd": round(need * c, 2),
                         "reason": "no surplus at any plant" if not donors else "partial surplus only"})
    # scene 3: no movement for 24 months or more
    eo = []
    for b in balances:
        idle = (today - dt.date.fromisoformat(b["last_issue_date"])).days
        if idle >= 730 and b["curbal"] > 0:
            v = b["curbal"] * cost[b["itemnum"]]
            eo.append({"item": b["itemnum"], "storeroom": b["storeroom"], "units": b["curbal"], "months_idle": round(idle / 30.4),
                       "value_usd": round(v, 2), "annual_carrying_cost_usd": round(v * carry, 2), "lifecycle": meta[b["itemnum"]]["lifecycle"]})
    # scene 4: criticality A at or below its reorder point
    crit_a = []
    for b in balances:
        m = meta[b["itemnum"]]
        avail = b["curbal"] - reserved.get((b["itemnum"], b["storeroom"]), 0)
        if m["criticality"] == "A" and avail <= b["minlevel"]:
            crit_a.append({"item": b["itemnum"], "storeroom": b["storeroom"], "available": avail, "reorder_point": b["minlevel"],
                           "asset": m["equipment"], "asset_criticality": m["asset_criticality"], "approval": "mandatory (criticality A)"})
    tot = lambda rows, k: round(sum(r[k] for r in rows), 2)  # noqa: E731
    N, V = 18000, 9_000_000  # target site: material numbers, stores inventory value
    eo_rate = tot(eo, "value_usd") / total_value
    move_rate = tot(moves, "purchase_avoided_usd") / total_value
    short_rate = len(at_risk) / len(balances)
    projection = {
        "label": "projection from industry benchmarks",
        "inputs": {"material_numbers": N, "stores_inventory_usd": V, "positions": round(N * len(balances) / len(items)),
                   "benchmarks": {"duplicate_rate": 0.12, "obsolete_rate": 0.08, "carrying_cost": carry, "inventory_reduction": 0.20}},
        "duplicates": {"material_numbers": round(N * 0.12), "formula": "18,000 x 12%% duplicate rate (slice measured: %d of %d = %.0f%%)" % (sum(len(g) for g in dups), len(items), 100.0 * sum(len(g) for g in dups) / len(items))},
        "obsolete_stock_usd": {"value": round(V * 0.08), "formula": "$9,000,000 x 8%% obsolete rate (slice measured E&O share: %.1f%%)" % (100 * eo_rate)},
        "obsolete_carrying_cost_usd_per_year": {"value": round(V * 0.08 * carry), "formula": "$9,000,000 x 8% x 25% carrying cost"},
        "inventory_reduction_usd": {"value": round(V * 0.20), "formula": "$9,000,000 x ~20% average inventory reduction (duplicates, obsolescence, excess; components overlap, not additive)"},
        "carrying_cost_saved_usd_per_year": {"value": round(V * 0.20 * carry), "formula": "$1,800,000 x 25% carrying cost"},
        "purchases_avoided_by_moving_usd": {"value": round(V * move_rate), "formula": "$9,000,000 x slice measured move-instead-of-buy rate %.1f%% (%s / %s)" % (100 * move_rate, "${:,.0f}".format(tot(moves, "purchase_avoided_usd")), "${:,.0f}".format(total_value))},
        "short_positions": {"value": round(N * len(balances) / len(items) * short_rate), "formula": "%d positions x slice measured %.1f%% short (%d of %d)" % (round(N * len(balances) / len(items)), 100 * short_rate, len(at_risk), len(balances))},
    }
    return {
        "as_of": str(today),
        "scope": "%d-SKU critical-spares slice of %s (plant 1710 %s, plant 1720 %s)" % (len(items), PROFILE["customer"]["name"], PROFILE["plants"]["1710"]["name"], PROFILE["plants"]["1720"]["name"]),
        "carrying_cost_rate": carry,
        "inventory": {"total_value_usd": total_value, "sku_count": len(items), "stocked_positions": len(balances)},
        "scene1_master_data": {"duplicate_groups": len(dups), "duplicate_items": sum(len(g) for g in dups),
                               "records_cleansed_to_noun_modifier": len(items),
                               "discontinued_with_successor": sum(1 for i in items if i["lifecycle"] == "DISCONTINUED"),
                               "inventory_freed_usd": round(freed_dup, 2), "detail": dup_rows},
        "scene2_move_dont_buy": {"short_positions": len(at_risk), "solved_by_transfer": len(moves), "need_purchase": len(buys), "covered_by_in_transit": len(covered),
                                 "purchase_avoided_usd": tot(moves, "purchase_avoided_usd"), "transfers": moves, "purchases": buys},
        "scene3_eo": {"positions": len(eo), "value_usd": tot(eo, "value_usd"), "annual_carrying_cost_usd": tot(eo, "annual_carrying_cost_usd"), "detail": eo},
        "scene4_critical_approval": {"positions": len(crit_a), "detail": crit_a},
        "site_projection": projection,
        "headline": {"stockout_positions_resolved_by_transfer": len(moves), "capital_freed_or_avoided_usd": round(freed_dup + tot(moves, "purchase_avoided_usd"), 2),
                     "eo_value_usd": tot(eo, "value_usd"), "duplicates_found": len(dups)},
    }


def _replace(path, fill, **kw):
    """Write to a temp file, then rename it over path, so a reader never sees a half-written file."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8", **kw) as f:
        fill(f)
    os.replace(tmp, path)


def write(out_dir, today=None, episode=None):
    d = build(today, episode=episode)
    os.makedirs(out_dir, exist_ok=True)
    for name, rows in d.items():
        _replace(os.path.join(out_dir, f"{name}.json"), lambda f, rows=rows: json.dump(rows, f, indent=1))
        if isinstance(rows, list) and rows:
            if name == "workorders":
                flat = [{**{k: v for k, v in w.items() if k != "materials"}, **m} for w in rows for m in w["materials"]]
            else:
                flat = rows
            def fill_csv(f, flat=flat):
                wr = csv.DictWriter(f, fieldnames=list(flat[0].keys()))
                wr.writeheader()
                wr.writerows(flat)
            _replace(os.path.join(out_dir, f"{name}.csv"), fill_csv, newline="")
    _replace(os.path.join(out_dir, "SCENARIO.md"), lambda f: f.write(scenario_md(d["meta"]["as_of"], d["kpis"])))
    return d


def scenario_md(as_of, k):
    s1, s2, s3, s4, inv, h, p = (k["scene1_master_data"], k["scene2_move_dont_buy"], k["scene3_eo"], k["scene4_critical_approval"], k["inventory"], k["headline"], k["site_projection"])
    return f"""# Planted scenario (as of {as_of}, seed {SEED})

## Customer archetype

{PROFILE["customer"]["name"]} (fictional, {PROFILE["customer"]["business"]}, headquartered in {PROFILE["customer"]["hq"]}) with two plants: Plant 1710 {PROFILE["plants"]["1710"]["name"]} in {PROFILE["plants"]["1710"]["city"]}, {PROFILE["plants"]["1710"]["state"]} (Maximo site BEDFORD)
and Plant 1720 {PROFILE["plants"]["1720"]["name"]} in {PROFILE["plants"]["1720"]["city"]}, {PROFILE["plants"]["1720"]["state"]} (Maximo site NASHUA). People, assets and addresses live in `customer_profile.json`. The Maximo identifiers (org EAGLENA, sites, storerooms) are IBM's sample organization. SAP S/4HANA holds
materials and purchasing, IBM Maximo maintenance. The plant is asset-heavy, has grown by acquisition (two item-numbering schemes, mixed legacy descriptions), and keeps critical spares
for reactors, feed pumps, dryers, conveyors and PLC control racks. The data is a {inv["sku_count"]}-SKU critical-spares slice: {inv["stocked_positions"]} stocked positions worth ${inv["total_value_usd"]:,.0f}.
Descriptions in `items.json` (`description`) are the dirty legacy text; `cleansed_description` is the noun-modifier target; UNSPSC is class level and illustrative.
Terminology and benchmarks (12% duplicates, 8% obsolete, 25% carrying cost) follow `MARKET_CONTEXT.md`.

## Quantified pain, executed fix, before/after (computed in `kpis.json`)

| Scene | Pain (before) | Agent fix | After |
|---|---|---|---|
| 1 Master data | {s1["records_cleansed_to_noun_modifier"]} legacy descriptions, {s1["duplicate_groups"]} duplicate group (BRG-6310 / BRG-6310-SKF, same SKF 6310-2RS1), {s1["discontinued_with_successor"]} discontinued parts with no successor recorded in the ERP | cleansed noun-modifier records, merge recommendation | ${s1["inventory_freed_usd"]:,.0f} of duplicated stock freed at CENTRAL; successors linked |
| 2 Move, don't buy | {s2["short_positions"]} positions below safety stock (net of work-order reservations) while surplus sits elsewhere | {s2["solved_by_transfer"]} transfers/STOs, {s2["need_purchase"]} purchase where nothing can be moved, {s2["covered_by_in_transit"]} covered by in-transit | ${s2["purchase_avoided_usd"]:,.0f} of purchases avoided, supplier lead times of 4 to 41 days avoided |
| 3 E&O | {s3["positions"]} positions idle 24+ months, ${s3["value_usd"]:,.0f} | redeploy (IMP-PMP-4X3 to the plant with demand) or surplus block | ${s3["annual_carrying_cost_usd"]:,.0f} per year carrying cost at 25% |
| 4 Critical approval | {s4["positions"]} criticality-A positions at or below reorder point on critical assets (P-207A, rack R-3) | approval-gated STO / requisition | executed only after approval, audited, reversible |

Headline: {h["duplicates_found"]} duplicate group found, ${h["capital_freed_or_avoided_usd"]:,.0f} freed or avoided, {h["stockout_positions_resolved_by_transfer"]} stock-out positions resolved by transfer, ${h["eo_value_usd"]:,.0f} E&O identified.
(Hero numbers in the table below, e.g. $2,560 for the SEAL-3300 STO, are the agent's restore-to-target quantities.)

## Site projection (projection from industry benchmarks)

Scaled to {p["inputs"]["material_numbers"]:,} material numbers and ${p["inputs"]["stores_inventory_usd"]:,} stores inventory (`kpis.json` > `site_projection`):

| Metric | Value | Formula |
|---|---|---|
| Duplicate material numbers | {p["duplicates"]["material_numbers"]:,} | {p["duplicates"]["formula"]} |
| Obsolete stock | ${p["obsolete_stock_usd"]["value"]:,} | {p["obsolete_stock_usd"]["formula"]} |
| Obsolete carrying cost per year | ${p["obsolete_carrying_cost_usd_per_year"]["value"]:,} | {p["obsolete_carrying_cost_usd_per_year"]["formula"]} |
| Inventory reduction | ${p["inventory_reduction_usd"]["value"]:,} | {p["inventory_reduction_usd"]["formula"]} |
| Carrying cost saved per year | ${p["carrying_cost_saved_usd_per_year"]["value"]:,} | {p["carrying_cost_saved_usd_per_year"]["formula"]} |
| Purchases avoided by moving stock | ${p["purchases_avoided_by_moving_usd"]["value"]:,} | {p["purchases_avoided_by_moving_usd"]["formula"]} |
| Short positions | {p["short_positions"]["value"]:,} | {p["short_positions"]["formula"]} |

## Detail

Org EAGLENA. Maximo BEDFORD (CENTRAL, SATELLITE) = SAP plant 1710 (171A, 171B); NASHUA (NASH-MAIN) = plant 1720 (172A).
Item numbers are used as SAP material numbers on the mock; on the real appliance `config/material_map.json` maps them to FAA demo materials.
Available = current balance - reserved by active work orders. Restore target = max(reorder point, safety stock). A storeroom is short when
available (plus inbound in transit) is below safety stock. Sources keep their own reorder point; same plant is preferred, then lowest transfer cost, then largest surplus.

| # | Case | Item | Planted data | Expected agent outcome |
|---|------|------|--------------|------------------------|
| 1 | Intra-plant move | BRG-6205 (B, $14.20) | SATELLITE cur 1, WO-10231 (APPR, due +3d) reserves 4, so available -3. CENTRAL cur 18, reserved 2. | `transfer`, intra_plant, CENTRAL -> SATELLITE qty 7. SAP movement 311 171A->171B. Maximo INVUSE TRANSFER inside BEDFORD. Needs human approval (not C). |
| 2 | Cross-plant STO | SEAL-3300 (A, $640) | NASH-MAIN cur 0, WO-20418 (due +2d) reserves 2, available -2. BEDFORD CENTRAL cur 9, reserved 1. | `transfer`, cross_plant, CENTRAL -> NASH-MAIN qty 4 ($2,560). SAP: PO type UB 1710->1720, outbound delivery, GI 641, GR 101 (or one-step 647). Maximo cross-site INVUSE. Criticality A so approval is mandatory. |
| 3 | Reservation trap | BLT-B68 (B) | SATELLITE cur 8 looks fine (min 4) but WO-10305 + WO-10306 reserve 7, so available 1 < safety stock 2. | `transfer` CENTRAL -> SATELLITE qty 3. Evidence shows current 8, reserved 7, available 1. A balance-only scan would miss it. |
| 4 | Excess and obsolete | IMP-PMP-4X3 (B, $1,850) | NASH-MAIN holds 6, no issue for 780 days (26 months), zero consumption in 12 months. BEDFORD CENTRAL cur 0, WO-10377 reserves 1. | `transfer` NASH-MAIN -> CENTRAL qty 2 with flags EXCESS_OBSOLETE. No purchase proposed ($3,700 avoided). |
| 4b | E&O with no demand | PLC-AI-8 (C) | NASH-MAIN holds 5, idle 820 days (27 months), discontinued (successor 1769-IF8), no demand anywhere. | `eo_review` (informational): redistribute or dispose, never buy. |
| 5 | Duplicate item | BRG-6310 / BRG-6310-SKF | Same SKF part 6310-2RS1 under two item numbers with different descriptions. BRG-6310 is short at SATELLITE while the twin has surplus at CENTRAL. | `duplicate_item` merge proposal (approval always required). Transfers for BRG-6310, which is merged away, are withheld until the merge is executed. |
| 6 | Buy, do not move | PLC-1756-IB16 (A, $890) | NASH-MAIN cur 0, WO-20455 (due +10d) reserves 3. CENTRAL has 1 at its reorder point, no surplus anywhere. Lead time 21d. | `requisition` qty 4 ($3,560), flag LEAD_TIME_EXCEEDS_DUE. Always needs approval. |
| 7a | Approval threshold, value | VFD-ACS580-15 (B, $2,400) | SATELLITE cur 0, WO-10412 (due +4d) reserves 3. CENTRAL surplus 5. | `transfer` qty 4 = $9,600 > $5,000: approval mandatory. |
| 7b | Auto-approvable | GSK-SPW-150 (C, $8.50) | SATELLITE cur 3 vs safety stock 10, no work order. CENTRAL 60. | `transfer` intra-plant qty 17 = $144.50: auto-approvable under policy, still dry-run unless `--execute`. |
| 8 | Inbound covers it | FLT-HYD-10M (B) | SATELLITE available -2, but 6 are already SHIPPED in INVUSE TR-9001 from CENTRAL. | `covered_by_in_transit` (informational), no new transfer. |
| 9 | System drift | VLV-BALL-2 (B) | Maximo CENTRAL 5, SAP 171A 3. | `reconciliation_drift` (blocked until reconciled). |
| 10 | Harmonization cluster | BRG-6205 + BRG-6205-B / -FAG / -NSK (+ -GEN) | One sealed 6205 deep-groove bearing (25x52x15) under five material numbers: SKF 6205-2RSH, "S.K.F." 6205 2RS1 (normalized MPN), FAG 6205-2RSR and NSK 6205DDU (interchange table), plus a description-only record (attributes + UNSPSC, review). Stock on four of them across both plants. | `duplicate_item` merge proposal, survivor BRG-6205 (most stock), SAP movement 309 per plant/storage location, reversal 310. BRG-6205-GEN is listed for review, not merged. The create gate blocks "BEARING 25X52X15 2RS" and points at BRG-6205. |

Case 5 (BRG-6310 / BRG-6310-SKF) is a second cluster of the same kind: survivor BRG-6310-SKF, normalized-MPN evidence. Replenishment for an item that is about to be merged away is withheld; the survivor keeps its normal proposals.

Filler items (BRG-6204, FLT-AIR-220, COUP-GRID-1060) add low-risk shortages with no work order so the inbox looks like a real week.
"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=HERE)
    ap.add_argument("--today")
    a = ap.parse_args()
    d = write(a.out, dt.date.fromisoformat(a.today) if a.today else None)
    print(f"wrote {len(d['items'])} items, {len(d['balances'])} balances, {len(d['workorders'])} work orders to {a.out}")
