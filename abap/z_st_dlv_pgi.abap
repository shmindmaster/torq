FUNCTION z_st_dlv_pgi
  IMPORTING
    VALUE(delivery) TYPE likp-vbeln
    VALUE(gi_date) TYPE likp-wadat_ist
  EXPORTING
    VALUE(error) TYPE xfeld
  TABLES
    return TYPE bapiret2_t.

  DATA ls_vbkok TYPE vbkok.
  DATA lt_vbpok TYPE STANDARD TABLE OF vbpok.
  DATA ls_vbpok TYPE vbpok.
  DATA lt_prot TYPE STANDARD TABLE OF prott.
  DATA ls_ret TYPE bapiret2.

  ls_vbkok-vbeln_vl = delivery.
  ls_vbkok-vbtyp_vl = 'J'.
  ls_vbkok-wabuc = 'X'.
  ls_vbkok-wadat_ist = gi_date.

  SELECT posnr, matnr, werks, lgort, lfimg, vrkme, meins FROM lips
    WHERE vbeln = @delivery INTO TABLE @DATA(lt_lips).
  LOOP AT lt_lips INTO DATA(ls_lips).
    CLEAR ls_vbpok.
    ls_vbpok-vbeln_vl = delivery.
    ls_vbpok-posnr_vl = ls_lips-posnr.
    ls_vbpok-vbeln = delivery.
    ls_vbpok-posnn = ls_lips-posnr.
    ls_vbpok-matnr = ls_lips-matnr.
    ls_vbpok-werks = ls_lips-werks.
    ls_vbpok-lgort = ls_lips-lgort.
    ls_vbpok-lfimg = ls_lips-lfimg.
    ls_vbpok-pikmg = ls_lips-lfimg.
    ls_vbpok-vrkme = ls_lips-vrkme.
    ls_vbpok-meins = ls_lips-meins.
    APPEND ls_vbpok TO lt_vbpok.
  ENDLOOP.

  " local call: WS_DELIVERY_UPDATE_2 rejects remote calls (SAP note 2295840), so the wrapper calls it inside the system
  CALL FUNCTION 'WS_DELIVERY_UPDATE_2'
    EXPORTING
      vbkok_wa       = ls_vbkok
      synchron       = 'X'
      commit         = 'X'
      delivery       = delivery
      update_picking = 'X'
    TABLES
      vbpok_tab      = lt_vbpok
      prot           = lt_prot
    EXCEPTIONS
      OTHERS         = 1.
  IF sy-subrc <> 0.
    error = 'X'.
    ls_ret-type = 'E'.
    ls_ret-id = sy-msgid.
    ls_ret-number = sy-msgno.
    MESSAGE ID sy-msgid TYPE 'S' NUMBER sy-msgno WITH sy-msgv1 sy-msgv2 sy-msgv3 sy-msgv4 INTO ls_ret-message.
    APPEND ls_ret TO return.
  ENDIF.
  LOOP AT lt_prot INTO DATA(ls_prot) WHERE msgty CA 'EAX'.
    error = 'X'.
    CLEAR ls_ret.
    ls_ret-type = ls_prot-msgty.
    ls_ret-id = ls_prot-msgid.
    ls_ret-number = ls_prot-msgno.
    MESSAGE ID ls_prot-msgid TYPE 'S' NUMBER ls_prot-msgno WITH ls_prot-msgv1 ls_prot-msgv2 ls_prot-msgv3 ls_prot-msgv4 INTO ls_ret-message.
    APPEND ls_ret TO return.
  ENDLOOP.
  IF error = 'X'.
    CALL FUNCTION 'BAPI_TRANSACTION_ROLLBACK'.
  ENDIF.
ENDFUNCTION.
