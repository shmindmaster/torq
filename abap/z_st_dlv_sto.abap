FUNCTION z_st_dlv_sto
  IMPORTING
    VALUE(ship_point) TYPE bapidlvcreateheader-ship_point OPTIONAL
    VALUE(due_date) TYPE bapidlvcreateheader-due_date OPTIONAL
  EXPORTING
    VALUE(delivery) TYPE bapishpdelivnumb-deliv_numb
  TABLES
    stock_trans_items TYPE /syclo/sd_dlvreftosto_tab
    return TYPE bapiret2_t.

  DATA lv_err TYPE abap_bool.
  DATA lt_deliv TYPE STANDARD TABLE OF bapishpdelivnumb.
  DATA lt_created TYPE STANDARD TABLE OF bapidlvitemcreated.
  CALL FUNCTION 'BAPI_OUTB_DELIVERY_CREATE_STO'
    EXPORTING
      ship_point        = ship_point
      due_date          = due_date
    IMPORTING
      delivery          = delivery
    TABLES
      stock_trans_items = stock_trans_items
      deliveries        = lt_deliv
      created_items     = lt_created
      return            = return.
  LOOP AT return WHERE type CA 'EAX'.
    lv_err = abap_true.
    EXIT.
  ENDLOOP.
  IF lv_err = abap_true OR delivery IS INITIAL.
    CALL FUNCTION 'BAPI_TRANSACTION_ROLLBACK'.
  ELSE.
    CALL FUNCTION 'BAPI_TRANSACTION_COMMIT'
      EXPORTING
        wait = 'X'.
  ENDIF.
ENDFUNCTION.
