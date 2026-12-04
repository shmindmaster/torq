FUNCTION z_st_pr_create
  IMPORTING
    VALUE(material) TYPE matnr
    VALUE(plant) TYPE werks_d
    VALUE(sloc) TYPE lgort_d
    VALUE(quantity) TYPE bamng
    VALUE(unit) TYPE meins
    VALUE(deliv_date) TYPE eindt
    VALUE(pur_group) TYPE ekgrp
    VALUE(short_text) TYPE txz01 OPTIONAL
    VALUE(testrun) TYPE bapiflag-bapiflag OPTIONAL
  EXPORTING
    VALUE(number) TYPE banfn
  TABLES
    return TYPE bapiret2_t.

  DATA: ls_h   TYPE bapimereqheader,
        ls_hx  TYPE bapimereqheaderx,
        lt_i   TYPE STANDARD TABLE OF bapimereqitemimp,
        ls_i   TYPE bapimereqitemimp,
        lt_ix  TYPE STANDARD TABLE OF bapimereqitemx,
        ls_ix  TYPE bapimereqitemx,
        lv_err TYPE abap_bool.

  ls_h-pr_type = 'NB'.
  ls_hx-pr_type = 'X'.
  ls_i-preq_item = '00010'.
  ls_i-material_long = material.
  ls_i-plant = plant.
  ls_i-store_loc = sloc.
  ls_i-quantity = quantity.
  ls_i-unit = unit.
  ls_i-deliv_date = deliv_date.
  ls_i-pur_group = pur_group.
  ls_i-short_text = short_text.
  APPEND ls_i TO lt_i.
  ls_ix-preq_item = '00010'.
  ls_ix-material_long = 'X'.
  ls_ix-plant = 'X'.
  ls_ix-store_loc = 'X'.
  ls_ix-quantity = 'X'.
  ls_ix-unit = 'X'.
  ls_ix-deliv_date = 'X'.
  ls_ix-pur_group = 'X'.
  IF short_text IS NOT INITIAL.
    ls_ix-short_text = 'X'.
  ENDIF.
  APPEND ls_ix TO lt_ix.

  CALL FUNCTION 'BAPI_PR_CREATE'
    EXPORTING
      prheader  = ls_h
      prheaderx = ls_hx
      testrun   = testrun
    IMPORTING
      number    = number
    TABLES
      return    = return
      pritem    = lt_i
      pritemx   = lt_ix.
  LOOP AT return WHERE type CA 'EAX'.
    lv_err = abap_true.
    EXIT.
  ENDLOOP.
  IF lv_err = abap_true OR testrun = 'X' OR number IS INITIAL.
    CALL FUNCTION 'BAPI_TRANSACTION_ROLLBACK'.
  ELSE.
    CALL FUNCTION 'BAPI_TRANSACTION_COMMIT'
      EXPORTING
        wait = 'X'.
  ENDIF.
ENDFUNCTION.
