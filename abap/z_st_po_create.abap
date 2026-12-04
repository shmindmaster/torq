FUNCTION z_st_po_create
  IMPORTING
    VALUE(poheader) TYPE bapimepoheader
    VALUE(poheaderx) TYPE bapimepoheaderx
    VALUE(testrun) TYPE bapiflag-bapiflag OPTIONAL
  EXPORTING
    VALUE(exppurchaseorder) TYPE bapimepoheader-po_number
  TABLES
    poitem TYPE bapimepoitem_tp
    poitemx TYPE bapimepoitemx_tp
    poschedule TYPE bapimeposchedule_tp
    poschedulex TYPE bapimeposchedulx_tp
    return TYPE bapiret2_t.

  DATA lv_err TYPE abap_bool.
  CALL FUNCTION 'BAPI_PO_CREATE1'
    EXPORTING
      poheader          = poheader
      poheaderx         = poheaderx
      testrun           = testrun
    IMPORTING
      exppurchaseorder  = exppurchaseorder
    TABLES
      return            = return
      poitem            = poitem
      poitemx           = poitemx
      poschedule        = poschedule
      poschedulex       = poschedulex.
  LOOP AT return WHERE type CA 'EAX'.
    lv_err = abap_true.
    EXIT.
  ENDLOOP.
  IF lv_err = abap_true OR testrun = 'X' OR exppurchaseorder IS INITIAL.
    CALL FUNCTION 'BAPI_TRANSACTION_ROLLBACK'.
  ELSE.
    CALL FUNCTION 'BAPI_TRANSACTION_COMMIT'
      EXPORTING
        wait = 'X'.
  ENDIF.
ENDFUNCTION.
