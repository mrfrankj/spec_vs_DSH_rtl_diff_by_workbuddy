// ============================================================================
// aia_csr_pkg.sv
//
// Constants and combinational helpers for the RISC-V Advanced Interrupt
// Architecture (AIA v1.0) Chapter 2 CSR block.
//
// Reference: "The RISC-V Advanced Interrupt Architecture" V1.0 (full 104-page
//            specification, spec/riscv-interrupts.pdf), Chapter 2
//            "Control and Status Registers (CSRs) Added to Harts" (PDF pages 19-26)
// ============================================================================
package aia_csr_pkg;

  // --------------------------------------------------------------------------
  // CSR addresses (Chapter 2, Tables 2.1 / 2.2 / 2.3)
  // --------------------------------------------------------------------------
  // Machine-level (Table 2.1)
  localparam logic [11:0] CSR_MISELECT    = 12'h350; // MRW  XLEN
  localparam logic [11:0] CSR_MIREG       = 12'h351; // MRW  XLEN
  localparam logic [11:0] CSR_MIE         = 12'h304; // MRW  64
  localparam logic [11:0] CSR_MIP         = 12'h344; // MRW  64
  localparam logic [11:0] CSR_MTOPEI      = 12'h35C; // MRW  MXLEN (IMSIC only)
  localparam logic [11:0] CSR_MTOPI       = 12'hFB0; // MRO  MXLEN
  localparam logic [11:0] CSR_MIDELEG     = 12'h303; // MRW  64
  localparam logic [11:0] CSR_MVIEN       = 12'h308; // MRW  64 (S-mode only)
  localparam logic [11:0] CSR_MVIP        = 12'h309; // MRW  64 (S-mode only)
  localparam logic [11:0] CSR_MIDELEGH    = 12'h313; // MRW  32 (RV32, S-mode only)
  localparam logic [11:0] CSR_MIEH        = 12'h314; // MRW  32 (RV32)
  localparam logic [11:0] CSR_MVIENH      = 12'h318; // MRW  32 (RV32, S-mode only)
  localparam logic [11:0] CSR_MVIPH       = 12'h319; // MRW  32 (RV32, S-mode only)
  localparam logic [11:0] CSR_MIPH        = 12'h354; // MRW  32 (RV32)

  // Supervisor-level (Table 2.2)
  localparam logic [11:0] CSR_SISELECT    = 12'h150; // SRW  XLEN
  localparam logic [11:0] CSR_SIREG       = 12'h151; // SRW  XLEN
  localparam logic [11:0] CSR_SIE         = 12'h104; // SRW  64
  localparam logic [11:0] CSR_SIP         = 12'h144; // SRW  64
  localparam logic [11:0] CSR_STOPEI      = 12'h15C; // SRW  SXLEN (IMSIC only)
  localparam logic [11:0] CSR_STOPI       = 12'hDB0; // SRO  SXLEN
  localparam logic [11:0] CSR_SIEH        = 12'h114; // SRW  32 (RV32)
  localparam logic [11:0] CSR_SIPH        = 12'h154; // SRW  32 (RV32)

  // Hypervisor and VS-level (Table 2.3)
  localparam logic [11:0] CSR_HIDELEG     = 12'h603; // HRW  64
  localparam logic [11:0] CSR_HVIEN       = 12'h608; // HRW  64
  localparam logic [11:0] CSR_HVICTL      = 12'h609; // HRW  HSXLEN
  localparam logic [11:0] CSR_HVIP        = 12'h645; // HRW  64
  localparam logic [11:0] CSR_HVIPRIO1    = 12'h646; // HRW  64
  localparam logic [11:0] CSR_HVIPRIO2    = 12'h647; // HRW  64
  localparam logic [11:0] CSR_VSISELECT   = 12'h250; // HRW  XLEN
  localparam logic [11:0] CSR_VSIREG      = 12'h251; // HRW  XLEN
  localparam logic [11:0] CSR_VSIE        = 12'h204; // HRW  64
  localparam logic [11:0] CSR_VSIP        = 12'h244; // HRW  64
  localparam logic [11:0] CSR_VSTOPEI     = 12'h25C; // HRW  VSXLEN (IMSIC only)
  localparam logic [11:0] CSR_VSTOPI      = 12'hEB0; // HRO  VSXLEN
  localparam logic [11:0] CSR_HIDELEGH    = 12'h613; // HRW  32 (RV32)
  localparam logic [11:0] CSR_HVIENH      = 12'h618; // HRW  32 (RV32)
  localparam logic [11:0] CSR_HVIPH       = 12'h655; // HRW  32 (RV32)
  localparam logic [11:0] CSR_HVIPRIO1H   = 12'h656; // HRW  32 (RV32)
  localparam logic [11:0] CSR_HVIPRIO2H   = 12'h657; // HRW  32 (RV32)
  localparam logic [11:0] CSR_VSIEH       = 12'h214; // HRW  32 (RV32)
  localparam logic [11:0] CSR_VSIPH       = 12'h254; // HRW  32 (RV32)

  // Smcsrind / Sscsrind alias CSRs (mireg2..6, sireg2..6, vsireg2..6) are NOT
  // implemented by this block: they are defined by the separate Smcsrind /
  // Sscsrind extensions and the supplied Chapter 2 PDF does not assign them
  // CSR numbers.  The rules of section 2.1/2.2/2.3 that constrain those alias
  // CSRs only apply "if extension Smcsrind / Sscsrind is also implemented".
  // Since this hart does not implement those extensions, the condition never
  // applies.  (See README "Scope".)

  // Smstateen / Ssstateen state-enable CSRs (Section 2.5)
  // (Smstateen assigns mstateen0 = 0x30C, mstateen0h = 0x31C,
  //  hstateen0 = 0x60C, hstateen0h = 0x61C; the high halves hold bits
  //  63:32 on RV32, where bits 60, 59, 58 live.)
  localparam logic [11:0] CSR_MSTATEEN0   = 12'h30C; // MRW
  localparam logic [11:0] CSR_MSTATEEN0H  = 12'h31C; // MRW (RV32 only)
  localparam logic [11:0] CSR_HSTATEEN0   = 12'h60C; // HRW
  localparam logic [11:0] CSR_HSTATEEN0H  = 12'h61C; // HRW (RV32 only)

  // --------------------------------------------------------------------------
  // Chapter 2 state-enable bit positions in mstateen0 / hstateen0 (Section 2.5)
  // --------------------------------------------------------------------------
  localparam int unsigned STATEEN_SELECT = 60; // siselect,sireg,vsiselect,vsireg
  localparam int unsigned STATEEN_OTHER  = 59; // all other AIA state not in 60/58
  localparam int unsigned STATEEN_IMSIC  = 58; // all IMSIC state incl. stopei/vstopei

  // --------------------------------------------------------------------------
  // Default interrupt model constants (documented in README/ASSUMPTIONS)
  // Major interrupt numbers implemented in mip/mie:
  //   1 SSI, 3 MSI, 5 STI, 7 MTI, 9 SEI, 11 MEI, 12 SGEI, 13 LCOFI,
  //   16-23 and 32-47 local interrupts (AIA Section 5.1, Table 5.2)
  // --------------------------------------------------------------------------
  localparam logic [63:0] IRQ_MASK_DEFAULT =
      64'h0000_FFFF_00FF_3AAA; // bits 1,3,5,7,9,11,12,13,16..23,32..47

  // Interrupts that are software-writable in mip:
  //   SSIP(1), MSIP(3), STIP(5), LCOFI(13), local 16-23,32-47
  localparam logic [63:0] MIP_SW_MASK_DEFAULT =
      64'h0000_FFFF_00FF_202A;

  // Direct machine-level interrupts (never delegate-able: MSI 3, MTI 7, MEI 11)
  localparam logic [63:0] MIDELEG_RSVD0_MASK =
      64'h0000_0000_0000_0888;

  // Bits with dedicated hardware level sources (read-only in mip):
  //   MTIP(7), SEIP(9), MEIP(11), SGEIP(12)
  localparam logic [63:0] MIP_LEVEL_MASK =
      64'h0000_0000_0000_1A80;

  // Virtual interrupt bits of hvip directly writable per Privileged spec:
  //   VSSIP(2), VSTIP(6), VSEIP(10)
  localparam logic [63:0] HVIP_STD_MASK =
      64'h0000_0000_0000_0444;

  // hvictl field positions (AIA Section 6.3.2)
  localparam int unsigned HVICTL_VTI_BIT   = 30;
  localparam int unsigned HVICTL_IID_LSB   = 16;
  localparam int unsigned HVICTL_IID_WIDTH = 12;
  localparam int unsigned HVICTL_DPR_BIT   = 9;
  localparam int unsigned HVICTL_IPRIOM_BIT= 8;
  localparam int unsigned HVICTL_IPRIO_LSB = 0;
  localparam int unsigned HVICTL_IPRIO_WIDTH = 8;

  // --------------------------------------------------------------------------
  // AIA default priority order (Section 5.1, pages 56-57 of the full spec).
  // Lower rank = higher priority.  Returns 63 for interrupts that are not in
  // the standard default order (custom / unimplemented).
  // --------------------------------------------------------------------------
  function automatic logic [5:0] irq_default_rank(input logic [5:0] iid);
    case (iid)
      6'd47: irq_default_rank = 6'd0;
      6'd23: irq_default_rank = 6'd1;
      6'd46: irq_default_rank = 6'd2;
      6'd45: irq_default_rank = 6'd3;
      6'd22: irq_default_rank = 6'd4;
      6'd44: irq_default_rank = 6'd5;
      6'd43: irq_default_rank = 6'd6;
      6'd21: irq_default_rank = 6'd7;
      6'd42: irq_default_rank = 6'd8;
      6'd41: irq_default_rank = 6'd9;
      6'd20: irq_default_rank = 6'd10;
      6'd40: irq_default_rank = 6'd11;
      6'd11: irq_default_rank = 6'd12;
      6'd3:  irq_default_rank = 6'd13;
      6'd7:  irq_default_rank = 6'd14;
      6'd9:  irq_default_rank = 6'd15;
      6'd1:  irq_default_rank = 6'd16;
      6'd5:  irq_default_rank = 6'd17;
      6'd12: irq_default_rank = 6'd18;
      6'd10: irq_default_rank = 6'd19;
      6'd2:  irq_default_rank = 6'd20;
      6'd6:  irq_default_rank = 6'd21;
      6'd13: irq_default_rank = 6'd22;
      6'd39: irq_default_rank = 6'd23;
      6'd19: irq_default_rank = 6'd24;
      6'd38: irq_default_rank = 6'd25;
      6'd37: irq_default_rank = 6'd26;
      6'd18: irq_default_rank = 6'd27;
      6'd36: irq_default_rank = 6'd28;
      6'd35: irq_default_rank = 6'd29;
      6'd17: irq_default_rank = 6'd30;
      6'd34: irq_default_rank = 6'd31;
      6'd33: irq_default_rank = 6'd32;
      6'd16: irq_default_rank = 6'd33;
      6'd32: irq_default_rank = 6'd34;
      default: irq_default_rank = 6'd63;
    endcase
  endfunction

  // IMSIC indirect window layout (AIA Chapter 3, Section 3.7)
  localparam logic [7:0] IMSIC_SEL_EIDELIVERY  = 8'h70;
  localparam logic [7:0] IMSIC_SEL_EITHRESHOLD = 8'h72;

  // Is this *iselect value one of the "reserved" values inside 0x70-0xFF?
  // (0x71, 0x73-0x7F read zero and ignore writes when an IMSIC exists)
  function automatic logic imsic_sel_reserved(input logic [7:0] sel);
    imsic_sel_reserved = (sel == 8'h71) || (sel >= 8'h73 && sel <= 8'h7F);
  endfunction

  // eip / eie register addresses:
  //   0x80-0xBF  eip0-eip63
  //   0xC0-0xFF  eie0-eie63
  // On RV64 the odd-numbered ones do not exist (illegal / virtual exception).
  function automatic logic imsic_sel_is_eip(input logic [7:0] sel);
    imsic_sel_is_eip = (sel >= 8'h80) && (sel <= 8'hBF);
  endfunction

  function automatic logic imsic_sel_is_eie(input logic [7:0] sel);
    imsic_sel_is_eie = (sel >= 8'hC0) && (sel <= 8'hFF);
  endfunction

  function automatic logic imsic_sel_odd_missing(input logic [7:0] sel,
                                                 input logic       xlen64);
    // On RV64, eip1,3,..eip63 and eie1,3,..eie63 do not exist.
    imsic_sel_odd_missing = xlen64 &&
                            ((imsic_sel_is_eip(sel) && sel[0]) ||
                             (imsic_sel_is_eie(sel) && sel[0]));
  endfunction

endpackage : aia_csr_pkg
