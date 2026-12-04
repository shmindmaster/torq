FUNCTION z_st_goodsmvt_cancel
  IMPORTING
    VALUE(materialdocument) TYPE bapi2017_gm_head_02-mat_doc
    VALUE(matdocumentyear) TYPE bapi2017_gm_head_02-doc_year
    VALUE(goodsmvt_pstng_date) TYPE bapi2017_gm_head_02-pstng_date OPTIONAL
  EXPORTING
    VALUE(rev_materialdocument) TYPE bapi2017_gm_head_ret-mat_doc
    VALUE(rev_matdocumentyear) TYPE bapi2017_gm_head_ret-doc_year
  TABLES
    return TYPE bapiret2_t.

  DATA ls_ret TYPE bapi2017_gm_head_ret.
  DATA lv_err TYPE abap_bool.
  CALL FUNCTION 'BAPI_GOODSMVT_CANCEL'
    EXPORTING
      materialdocument    = materialdocument
      matdocumentyear     = matdocumentyear
      goodsmvt_pstng_date = goodsmvt_pstng_date
    IMPORTING
      goodsmvt_headret    = ls_ret
    TABLES
      return              = return.
  rev_materialdocument = ls_ret-mat_doc.
  rev_matdocumentyear  = ls_ret-doc_year.
  LOOP AT return WHERE type CA 'EAX'.
    lv_err = abap_true.
    EXIT.
  ENDLOOP.
  IF lv_err = abap_true.
    CALL FUNCTION 'BAPI_TRANSACTION_ROLLBACK'.
  ELSE.
    CALL FUNCTION 'BAPI_TRANSACTION_COMMIT'
      EXPORTING
        wait = 'X'.
  ENDIF.
ENDFUNCTION.
