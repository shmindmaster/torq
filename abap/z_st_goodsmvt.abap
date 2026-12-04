FUNCTION z_st_goodsmvt
  IMPORTING
    VALUE(goodsmvt_header) TYPE bapi2017_gm_head_01
    VALUE(goodsmvt_code) TYPE bapi2017_gm_code
    VALUE(testrun) TYPE bapi2017_gm_gen-testrun OPTIONAL
  EXPORTING
    VALUE(materialdocument) TYPE bapi2017_gm_head_ret-mat_doc
    VALUE(matdocumentyear) TYPE bapi2017_gm_head_ret-doc_year
  TABLES
    goodsmvt_item TYPE bapi2017_gm_item_create_t
    return TYPE bapiret2_t.

  DATA ls_ret TYPE bapi2017_gm_head_ret.
  DATA lv_err TYPE abap_bool.
  CALL FUNCTION 'BAPI_GOODSMVT_CREATE'
    EXPORTING
      goodsmvt_header  = goodsmvt_header
      goodsmvt_code    = goodsmvt_code
      testrun          = testrun
    IMPORTING
      goodsmvt_headret = ls_ret
      materialdocument = materialdocument
      matdocumentyear  = matdocumentyear
    TABLES
      goodsmvt_item    = goodsmvt_item
      return           = return.
  LOOP AT return WHERE type CA 'EAX'.
    lv_err = abap_true.
    EXIT.
  ENDLOOP.
  IF lv_err = abap_true OR testrun = 'X'.
    CALL FUNCTION 'BAPI_TRANSACTION_ROLLBACK'.
  ELSE.
    CALL FUNCTION 'BAPI_TRANSACTION_COMMIT'
      EXPORTING
        wait = 'X'.
  ENDIF.
ENDFUNCTION.
