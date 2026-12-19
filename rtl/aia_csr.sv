// ============================================================================
// aia_csr.sv
//
// RISC-V Advanced Interrupt Architecture (AIA v1.0), Chapter 2:
// "Control and Status Registers (CSRs) Added to Harts"
//
// Implements:
//   * every CSR of Tables 2.1, 2.2 and 2.3 (machine, supervisor, hypervisor
//     and VS level, plus the RV32 high-half aliases)
//   * the *iselect / *ireg indirect-register windows and their reserved /
//     inaccessible / custom range rules (Sections 2.1-2.3)
//   * the virtual-instruction-exception rules for stopei/vstopei, sireg and
//     vsireg (Sections 2.3, 2.4)
//   * access control by mstateen0 / hstateen0 bits 60, 59, 58
//     (Section 2.5, including the pre-ratification-draft corrections)
//   * interrupt state (mie/mip/mideleg, sie/sip, mvien/mvip, hideleg, hvien,
//     hvip, hvictl, hviprio1/2, vsie/vsip) with the views of AIA Tables 5.4
//     and 6.1
//   * mtopi / stopi / vstopi (Sections 5.2.2, 5.4.2, 6.3.3) with the
//     read-only-zero iprio arrays (so the simplified IPRIO=1 form applies)
//   * a minimal IMSIC interrupt-file model (machine, supervisor, one guest
//     file) for the 0x70-0xFF indirect window and the *topei CSRs
//
// Interface convention:
//   csr_re : the instruction reads the CSR
//   csr_we : the instruction writes the CSR (for CSRRS/CSRRC with rs1=x0 the
//            integrator must clear csr_we)
//   csr_illegal / csr_virtual : combinational exception indication, valid for
//            the current csr_addr / priv / virt.  When asserted, no read or
//            write side effect takes place (the integrator suppresses them).
// ============================================================================
module aia_csr #(
  parameter int unsigned MXLEN         = 64,   // 32 or 64
  parameter int unsigned SXLEN         = 64,   // 32 or 64 (HSXLEN == SXLEN)
  parameter int unsigned VSXLEN        = 64,   // 32 or 64
  parameter int unsigned UXLEN         = 64,   // 32 or 64
  parameter bit          HAS_S         = 1,    // supervisor mode
  parameter bit          HAS_H         = 1,    // hypervisor extension
  parameter bit          HAS_IMSIC     = 1,    // IMSIC (machine + supervisor + guest file)
  parameter int unsigned GEILEN        = 1,    // guest interrupt files, valid VGEIN = 1..GEILEN
  parameter int unsigned NUM_IDS       = 63,   // IMSIC identities 1..NUM_IDS
  parameter bit          HAS_SMSTATEEN = 1,    // Smstateen / Ssstateen state-enable CSRs
  parameter logic [63:0] IRQ_MASK      = 64'h0000_FFFF_00FF_3AAA
) (
  input  logic        clk,
  input  logic        rst_n,

  // CSR instruction interface
  input  logic [11:0] csr_addr,
  input  logic        csr_re,
  input  logic        csr_we,
  input  logic [63:0] csr_wdata,
  input  logic [1:0]  priv,        // 0=U, 1=S, 2=reserved, 3=M
  input  logic        virt,        // V bit (V=0 in M-mode)
  input  logic [5:0]  vgein_i,     // hstatus.VGEIN (guest interrupt file number)
  output logic [63:0] csr_rdata,
  output logic        csr_illegal,
  output logic        csr_virtual,

  // hardware interrupt sources
  input  logic [63:0] hw_set_i,    // pulse: sets pending latch of software-writable mip bits
  input  logic [63:0] hw_level_i,  // level: MTIP[7], SEIP[9], MEIP[11], SGEIP[12]

  // interrupt state outputs
  output logic [63:0] mip_o,
  output logic [63:0] mie_o,
  output logic [63:0] mideleg_o,
  output logic [63:0] mvien_o,
  output logic [63:0] mvip_o,
  output logic [63:0] sie_o,
  output logic [63:0] sip_o,
  output logic [63:0] vsie_o,
  output logic [63:0] vsip_o,
  output logic [63:0] mtopi_o,
  output logic [63:0] stopi_o,
  output logic [63:0] vstopi_o,
  output logic        irq_m_pending_o,
  output logic        irq_s_pending_o,
  output logic        irq_vs_pending_o
);

  import aia_csr_pkg::*;

  // --------------------------------------------------------------------------
  // local constants derived from parameters
  // --------------------------------------------------------------------------
  localparam logic [63:0] LSW64 = 64'hFFFF_FFFF_FFFF_FFFF;
  localparam logic [63:0] LSW32 = 64'h0000_0000_FFFF_FFFF;

  // bits >= 13: 13,16..23,32..47 for the default IRQ_MASK
  localparam logic [63:0] IRQ_BITS_GE13   = IRQ_MASK & ~64'h0000_0000_0000_1FFF;
  localparam logic [63:0] MIP_SW_MASK     = IRQ_MASK & ~MIP_LEVEL_MASK;
  localparam logic [63:0] MIDELEG_MASK    = IRQ_MASK & ~MIDELEG_RSVD0_MASK;
  localparam logic [63:0] MVIEN_WR_MASK   = (IRQ_MASK & 64'h0000_0000_0000_0202) |
                                            IRQ_BITS_GE13;  // bits 1, 9 and 13..63
  localparam logic [63:0] HVIP_WR_MASK    = HVIP_STD_MASK | IRQ_BITS_GE13;
  localparam logic [63:0] HVIEN_WR_MASK   = IRQ_BITS_GE13;
  localparam logic [63:0] VSIE_VIRT_MASK  = IRQ_BITS_GE13;
  localparam logic [63:0] MSTATEEN_WMASK  = HAS_IMSIC ? 64'h1C00_0000_0000_0000
                                                      : 64'h1800_0000_0000_0000;
  localparam logic [63:0] HSTATEEN_WMASK  = (HAS_IMSIC && (GEILEN > 0))
                                            ? 64'h1C00_0000_0000_0000
                                            : 64'h1800_0000_0000_0000;
  localparam logic [31:0] HVICTL_WMASK    = 32'h4FFF_03FF; // VTI[30], IID[27:16], DPR[9], IPRIOM[8], IPRIO[7:0]

  // --------------------------------------------------------------------------
  // CSR identifiers
  // --------------------------------------------------------------------------
  typedef enum logic [5:0] {
    ID_NONE = 6'd0,
    ID_MISELECT, ID_MIREG, ID_MIE, ID_MIP, ID_MTOPEI, ID_MTOPI,
    ID_MIDELEG, ID_MVIEN, ID_MVIP, ID_MIDELEGH, ID_MIEH, ID_MVIENH,
    ID_MVIPH, ID_MIPH, ID_MSTATEEN0,
    ID_SISELECT, ID_SIREG, ID_SIE, ID_SIP, ID_STOPEI, ID_STOPI, ID_SIEH, ID_SIPH,
    ID_HIDELEG, ID_HVIEN, ID_HVICTL, ID_HVIP, ID_HVIPRIO1, ID_HVIPRIO2,
    ID_VSISELECT, ID_VSIREG, ID_VSIE, ID_VSIP, ID_VSTOPEI, ID_VSTOPI,
    ID_HIDELEGH, ID_HVIENH, ID_HVIPH, ID_HVIPRIO1H, ID_HVIPRIO2H,
    ID_VSIEH, ID_VSIPH, ID_HSTATEEN0, ID_MSTATEEN0H, ID_HSTATEEN0H
  } csr_id_t;

  function automatic csr_id_t decode_csr(input logic [11:0] addr);
    case (addr)
      CSR_MISELECT:  decode_csr = ID_MISELECT;
      CSR_MIREG:     decode_csr = ID_MIREG;
      CSR_MIE:       decode_csr = ID_MIE;
      CSR_MIP:       decode_csr = ID_MIP;
      CSR_MTOPEI:    decode_csr = ID_MTOPEI;
      CSR_MTOPI:     decode_csr = ID_MTOPI;
      CSR_MIDELEG:   decode_csr = ID_MIDELEG;
      CSR_MVIEN:     decode_csr = ID_MVIEN;
      CSR_MVIP:      decode_csr = ID_MVIP;
      CSR_MIDELEGH:  decode_csr = ID_MIDELEGH;
      CSR_MIEH:      decode_csr = ID_MIEH;
      CSR_MVIENH:    decode_csr = ID_MVIENH;
      CSR_MVIPH:     decode_csr = ID_MVIPH;
      CSR_MIPH:      decode_csr = ID_MIPH;
      CSR_MSTATEEN0: decode_csr = ID_MSTATEEN0;
      CSR_SISELECT:  decode_csr = ID_SISELECT;
      CSR_SIREG:     decode_csr = ID_SIREG;
      CSR_SIE:       decode_csr = ID_SIE;
      CSR_SIP:       decode_csr = ID_SIP;
      CSR_STOPEI:    decode_csr = ID_STOPEI;
      CSR_STOPI:     decode_csr = ID_STOPI;
      CSR_SIEH:      decode_csr = ID_SIEH;
      CSR_SIPH:      decode_csr = ID_SIPH;
      CSR_HIDELEG:   decode_csr = ID_HIDELEG;
      CSR_HVIEN:     decode_csr = ID_HVIEN;
      CSR_HVICTL:    decode_csr = ID_HVICTL;
      CSR_HVIP:      decode_csr = ID_HVIP;
      CSR_HVIPRIO1:  decode_csr = ID_HVIPRIO1;
      CSR_HVIPRIO2:  decode_csr = ID_HVIPRIO2;
      CSR_VSISELECT: decode_csr = ID_VSISELECT;
      CSR_VSIREG:    decode_csr = ID_VSIREG;
      CSR_VSIE:      decode_csr = ID_VSIE;
      CSR_VSIP:      decode_csr = ID_VSIP;
      CSR_VSTOPEI:   decode_csr = ID_VSTOPEI;
      CSR_VSTOPI:    decode_csr = ID_VSTOPI;
      CSR_HIDELEGH:  decode_csr = ID_HIDELEGH;
      CSR_HVIENH:    decode_csr = ID_HVIENH;
      CSR_HVIPH:     decode_csr = ID_HVIPH;
      CSR_HVIPRIO1H: decode_csr = ID_HVIPRIO1H;
      CSR_HVIPRIO2H: decode_csr = ID_HVIPRIO2H;
      CSR_VSIEH:     decode_csr = ID_VSIEH;
      CSR_VSIPH:     decode_csr = ID_VSIPH;
      CSR_HSTATEEN0: decode_csr = ID_HSTATEEN0;
      CSR_MSTATEEN0H: decode_csr = ID_MSTATEEN0H;
      CSR_HSTATEEN0H: decode_csr = ID_HSTATEEN0H;
      default:       decode_csr = ID_NONE;
    endcase
  endfunction

  function automatic logic is_high_half(input csr_id_t id);
    case (id)
      ID_MIDELEGH, ID_MIEH, ID_MVIENH, ID_MVIPH, ID_MIPH,
      ID_SIEH, ID_SIPH, ID_HIDELEGH, ID_HVIENH, ID_HVIPH,
      ID_HVIPRIO1H, ID_HVIPRIO2H, ID_VSIEH, ID_VSIPH,
      ID_MSTATEEN0H, ID_HSTATEEN0H: is_high_half = 1'b1;
      default: is_high_half = 1'b0;
    endcase
  endfunction

  // effective CSR after VS-mode substitution of supervisor CSRs
  function automatic csr_id_t vs_alias(input csr_id_t id);
    case (id)
      ID_SISELECT: vs_alias = ID_VSISELECT;
      ID_SIREG:    vs_alias = ID_VSIREG;
      ID_SIE:      vs_alias = ID_VSIE;
      ID_SIP:      vs_alias = ID_VSIP;
      ID_STOPEI:   vs_alias = ID_VSTOPEI;
      ID_STOPI:    vs_alias = ID_VSTOPI;
      ID_SIEH:     vs_alias = ID_VSIEH;
      ID_SIPH:     vs_alias = ID_VSIPH;
      default:     vs_alias = id;
    endcase
  endfunction

  function automatic logic is_vs_csr(input csr_id_t id);
    case (id)
      ID_VSISELECT, ID_VSIREG, ID_VSIE, ID_VSIP, ID_VSTOPEI, ID_VSTOPI,
      ID_VSIEH, ID_VSIPH: is_vs_csr = 1'b1;
      default: is_vs_csr = 1'b0;
    endcase
  endfunction

  function automatic logic is_m_csr(input csr_id_t id);
    case (id)
      ID_MISELECT, ID_MIREG, ID_MIE, ID_MIP, ID_MTOPEI, ID_MTOPI,
      ID_MIDELEG, ID_MVIEN, ID_MVIP, ID_MIDELEGH, ID_MIEH, ID_MVIENH,
      ID_MVIPH, ID_MIPH, ID_MSTATEEN0: is_m_csr = 1'b1;
      default: is_m_csr = 1'b0;
    endcase
  endfunction

  function automatic logic is_s_csr(input csr_id_t id);
    case (id)
      ID_SISELECT, ID_SIREG, ID_SIE, ID_SIP, ID_STOPEI, ID_STOPI,
      ID_SIEH, ID_SIPH: is_s_csr = 1'b1;
      default: is_s_csr = 1'b0;
    endcase
  endfunction

  // architecture-level existence (feature parameters; XLEN handled separately)
  function automatic logic csr_feature_exists(input csr_id_t id);
    case (id)
      ID_NONE: csr_feature_exists = 1'b0;
      ID_MTOPEI, ID_STOPEI, ID_VSTOPEI: csr_feature_exists = HAS_IMSIC;
      ID_MVIEN, ID_MVIP, ID_MVIENH, ID_MVIPH: csr_feature_exists = HAS_S;
      ID_MSTATEEN0, ID_MSTATEEN0H: csr_feature_exists = HAS_SMSTATEEN;
      ID_SISELECT, ID_SIREG, ID_SIE, ID_SIP, ID_STOPI, ID_SIEH, ID_SIPH:
        csr_feature_exists = HAS_S;
      ID_HIDELEG, ID_HVIEN, ID_HVICTL, ID_HVIP, ID_HVIPRIO1, ID_HVIPRIO2,
      ID_VSISELECT, ID_VSIREG, ID_VSIE, ID_VSIP, ID_VSTOPI,
      ID_HIDELEGH, ID_HVIENH, ID_HVIPH, ID_HVIPRIO1H, ID_HVIPRIO2H,
      ID_VSIEH, ID_VSIPH: csr_feature_exists = HAS_H;
      ID_HSTATEEN0, ID_HSTATEEN0H: csr_feature_exists = HAS_SMSTATEEN && HAS_H;
      default: csr_feature_exists = 1'b1;
    endcase
  endfunction

  function automatic logic csr_read_only(input csr_id_t id);
    case (id)
      ID_MTOPI, ID_STOPI, ID_VSTOPI: csr_read_only = 1'b1;
      default: csr_read_only = 1'b0;
    endcase
  endfunction

  // --------------------------------------------------------------------------
  // State
  // --------------------------------------------------------------------------
  logic [7:0]  miselect_q;
  logic [8:0]  siselect_q, vsiselect_q;

  logic [63:0] mie_q;
  logic [63:0] mideleg_q;
  logic [63:0] mvien_q;
  logic [63:0] mvip_q;        // bits 13..63 storage of mvip
  logic [63:0] mip_sw_q;      // software-writable pending bits of mip
  logic        seip_sw_q;     // software-writable SEIP bit (mvip[9] when mvien[9]=0)
  logic        mvip_ssip_q;   // independent mvip[1] when mvien[1]=1
  logic        mvip_seip_q;   // independent mvip[9] when mvien[9]=1
  logic [63:0] sie_virt_q;    // independent sie bits when mideleg=0, mvien=1

  logic [63:0] hideleg_q;
  logic [63:0] hvip_q;
  logic [63:0] hvien_q;
  logic [31:0] hvictl_q;
  logic [63:0] vsie_virt_q;   // independent vsie bits when hideleg=0, hvien=1

  logic [63:0] mstateen0_q;
  logic [63:0] hstateen0_q;

  // --------------------------------------------------------------------------
  // Interrupt-file instances (machine, supervisor, guest)
  // --------------------------------------------------------------------------
  logic        m_file_we, s_file_we, v_file_we;
  logic [7:0]  m_file_sel, s_file_sel, v_file_sel;
  logic [63:0] m_file_rdata, s_file_rdata, v_file_rdata;
  logic [63:0] m_topei, s_topei, v_topei;
  logic        m_claim, s_claim, v_claim;
  logic        m_file_irq, s_file_irq, v_file_irq;
  logic        xlen64;

  generate
    if (HAS_IMSIC) begin : g_imsic
      aia_imsic_file #(.NUM_IDS(NUM_IDS)) u_file_m (
        .clk(clk), .rst_n(rst_n),
        .sel_we(m_file_we), .sel(m_file_sel), .xlen64(xlen64),
        .wdata(csr_wdata), .rdata(m_file_rdata),
        .topei(m_topei), .claim(m_claim), .irq(m_file_irq));
      if (HAS_S) begin : g_s
        aia_imsic_file #(.NUM_IDS(NUM_IDS)) u_file_s (
          .clk(clk), .rst_n(rst_n),
          .sel_we(s_file_we), .sel(s_file_sel), .xlen64(xlen64),
          .wdata(csr_wdata), .rdata(s_file_rdata),
          .topei(s_topei), .claim(s_claim), .irq(s_file_irq));
      end else begin : g_no_s
        assign s_file_rdata = 64'h0;
        assign s_topei      = 64'h0;
        assign s_file_irq   = 1'b0;
      end
      if (HAS_H) begin : g_v
        aia_imsic_file #(.NUM_IDS(NUM_IDS)) u_file_v (
          .clk(clk), .rst_n(rst_n),
          .sel_we(v_file_we), .sel(v_file_sel), .xlen64(xlen64),
          .wdata(csr_wdata), .rdata(v_file_rdata),
          .topei(v_topei), .claim(v_claim), .irq(v_file_irq));
      end else begin : g_no_v
        assign v_file_rdata = 64'h0;
        assign v_topei      = 64'h0;
        assign v_file_irq   = 1'b0;
      end
    end else begin : g_no_imsic
      assign m_file_rdata = 64'h0;
      assign s_file_rdata = 64'h0;
      assign v_file_rdata = 64'h0;
      assign m_topei      = 64'h0;
      assign s_topei      = 64'h0;
      assign v_topei      = 64'h0;
      assign m_file_irq   = 1'b0;
      assign s_file_irq   = 1'b0;
      assign v_file_irq   = 1'b0;
    end
  endgenerate

  // --------------------------------------------------------------------------
  // Mode decode
  // --------------------------------------------------------------------------
  logic is_M, is_S, is_U, is_HS, is_VS, is_VU, is_vm;
  logic cur_xlen64;
  logic [63:0] lsw;

  always_comb begin
    is_M  = (priv == 2'b11);
    is_S  = (priv == 2'b01);
    is_U  = (priv == 2'b00);
    is_HS = is_S && !virt;
    is_VS = is_S && virt;
    is_VU = is_U && virt;
    is_vm = virt && !is_M;
    // current XLEN of the executing mode
    if (is_M) begin
      cur_xlen64 = (MXLEN == 64);
      xlen64     = (MXLEN == 64);
    end else if (is_vm) begin
      cur_xlen64 = (VSXLEN == 64);
      xlen64     = (VSXLEN == 64);
    end else if (is_S) begin
      cur_xlen64 = (SXLEN == 64);
      xlen64     = (SXLEN == 64);
    end else begin
      cur_xlen64 = (UXLEN == 64);
      xlen64     = (UXLEN == 64);
    end
    lsw = cur_xlen64 ? LSW64 : LSW32;
  end

  // VGEIN validity: number of an implemented guest interrupt file, not zero
  logic vgein_valid;
  assign vgein_valid = HAS_IMSIC && (vgein_i != 6'd0) && (32'(vgein_i) <= GEILEN);

  // --------------------------------------------------------------------------
  // Interrupt state views (Tables 5.4 and 6.1, Sections 5.3, 6.3.2)
  // --------------------------------------------------------------------------
  logic [63:0] mip_v, mie_v, mideleg_v, mvien_v, mvip_v, sie_v, sip_v;
  logic [63:0] hideleg_eff, hvip_eff, hvien_eff;
  logic [63:0] hideleg_wmask;
  logic [63:0] vsip_v, vsie_v;

  always_comb begin
    mie_v     = mie_q & IRQ_MASK;
    mideleg_v = mideleg_q & MIDELEG_MASK;
    mvien_v   = mvien_q & MVIEN_WR_MASK;

    // mip: software-writable pending bits | level-driven bits
    mip_v = mip_sw_q & MIP_SW_MASK;
    mip_v[7]  = hw_level_i[7];
    mip_v[9]  = hw_level_i[9] | s_file_irq | ((mvien_v[9] == 1'b0) ? seip_sw_q : 1'b0);
    mip_v[11] = hw_level_i[11] | m_file_irq;
    mip_v[12] = hw_level_i[12];
    mip_v = mip_v & IRQ_MASK;

    // mvip (Section 5.3)
    mvip_v = 64'h0;
    mvip_v[1] = mvien_v[1] ? mvip_ssip_q : mip_v[1];
    mvip_v[5] = mip_v[5];
    mvip_v[9] = mvien_v[9] ? mvip_seip_q : seip_sw_q;
    mvip_v     = (mvip_v & ~IRQ_BITS_GE13) | (mvip_q & IRQ_BITS_GE13);

    // sie / sip views (Table 5.4)
    sie_v = 64'h0;
    sip_v = 64'h0;
    for (int i = 0; i < 64; i++) begin
      if (mideleg_v[i]) begin
        sie_v[i] = mie_v[i];
        sip_v[i] = mip_v[i];
      end else if (mvien_v[i]) begin
        sie_v[i] = sie_virt_q[i];
        sip_v[i] = mvip_v[i];
      end
    end
    sie_v = sie_v & IRQ_BITS_GE13 | (sie_v & 64'h0000_0000_0000_1FFF);
    sip_v = sip_v & IRQ_BITS_GE13 | (sip_v & 64'h0000_0000_0000_1FFF);

    // hideleg: bits 2,6,10 standard; bits 13..63 only writable if delegated
    // in mideleg or filtered in mvien (Section 5.3 last paragraph)
    hideleg_wmask = HVIP_STD_MASK | ((mideleg_v | mvien_v) & IRQ_BITS_GE13);
    hideleg_eff   = hideleg_q & hideleg_wmask;

    hvip_eff  = hvip_q & HVIP_WR_MASK;
    hvien_eff = hvien_q & HVIEN_WR_MASK;

    // VS views (Table 6.1 for bits 13..63; Privileged/H-extension mapping
    // for bits 1,5,9,12)
    vsip_v = 64'h0;
    vsie_v = 64'h0;
    vsip_v[1]  = sip_v[1] | (hvip_eff[2] & hideleg_eff[2]);
    vsip_v[5]  = sip_v[5] | (hvip_eff[6] & hideleg_eff[6]);
    vsip_v[9]  = sip_v[9] | (hvip_eff[10] & hideleg_eff[10]);
    vsip_v[12] = sip_v[12];
    vsie_v[1]  = sie_v[1];
    vsie_v[5]  = sie_v[5];
    vsie_v[9]  = sie_v[9];
    vsie_v[12] = sie_v[12];
    for (int i = 13; i < 64; i++) begin
      if (IRQ_MASK[i]) begin
        if (hideleg_eff[i]) begin
          vsip_v[i] = sip_v[i];
          vsie_v[i] = sie_v[i];
        end else if (hvien_eff[i]) begin
          vsip_v[i] = hvip_eff[i];
          vsie_v[i] = vsie_virt_q[i];
        end
      end
    end
  end

  // hvictl fields
  logic        hvictl_vti;
  logic [11:0] hvictl_iid;
  logic        hvictl_dpr, hvictl_ipriom;
  logic [7:0]  hvictl_iprio;
  always_comb begin
    hvictl_vti   = hvictl_q[HVICTL_VTI_BIT];
    hvictl_iid   = hvictl_q[27:16];
    hvictl_dpr   = hvictl_q[HVICTL_DPR_BIT];
    hvictl_ipriom= hvictl_q[HVICTL_IPRIOM_BIT];
    hvictl_iprio = hvictl_q[7:0];
  end

  // --------------------------------------------------------------------------
  // Top-interrupt helpers
  // --------------------------------------------------------------------------
  function automatic logic [11:0] pick_iid(input logic [63:0] cand);
    logic        found;
    logic [5:0]  best_rank;
    logic [5:0]  iid6;
    logic [11:0] best;
    found     = 1'b0;
    best_rank = 6'd63;
    best      = 12'hFFF;
    for (int i = 0; i < 64; i++) begin
      if (cand[i]) begin
        iid6 = 6'(i);
        if (!found ||
            (irq_default_rank(iid6) < best_rank) ||
            ((irq_default_rank(iid6) == best_rank) && (i < int'(best)))) begin
          found     = 1'b1;
          best      = 12'(i);
          best_rank = irq_default_rank(iid6);
        end
      end
    end
    pick_iid = best;
  endfunction

  // --- mtopi (Section 5.2.2) ------------------------------------------------
  logic [11:0] mtopi_iid;
  logic [63:0] mtopi_val;
  logic [63:0] mtopi_cand;

  // --- stopi (Section 5.4.2) ------------------------------------------------
  logic [11:0] stopi_iid;
  logic [63:0] stopi_val;
  logic [63:0] stopi_cand;

  always_comb begin
    // mtopi: pending in mip, enabled in mie, not delegated by mideleg
    mtopi_cand = mip_v & mie_v & ~mideleg_v & IRQ_MASK;
    mtopi_iid  = pick_iid(mtopi_cand);
    mtopi_val  = (mtopi_iid == 12'hFFF) ? 64'h0
                                        : (({52'h0, mtopi_iid} << 16) | 64'h1);

    // stopi: pending in sip, enabled in sie, not delegated to VS by hideleg
    stopi_cand = sip_v & sie_v & ~hideleg_eff & IRQ_MASK;
    stopi_iid  = pick_iid(stopi_cand);
    stopi_val  = (stopi_iid == 12'hFFF) ? 64'h0
                                        : (({52'h0, stopi_iid} << 16) | 64'h1);
  end

  // --- vstopi (Section 6.3.3) -----------------------------------------------
  logic [63:0] vstopi_val;
  logic [11:0] vstopi_iid;
  logic        vstopi_valid;
  logic [8:0]  vstopi_iprio_sel;
  // temporaries for vstopi evaluation
  logic        v_sei_valid, v_hvictl_valid, v_other_valid, v_found;
  logic [8:0]  v_sei_key, v_hvictl_key, v_other_key, v_best_key;
  logic [5:0]  v_sei_rank, v_hvictl_rank, v_other_rank, v_best_rank, v_rank9;
  logic [11:0] v_other_iid, v_hvictl_iid, v_best_iid;
  logic [63:0] v_other_cand;

  always_comb begin: vstopi_comb
    v_rank9        = irq_default_rank(6'd9);
    v_sei_valid    = vsip_v[9] & vsie_v[9];
    v_sei_key      = 9'd256;
    if (vgein_valid && (v_topei[26:16] != 12'h0)) begin
      v_sei_key = (v_topei[10:0] > 11'd255) ? 9'd256 : v_topei[9:0];
    end else if ((vgein_i == 6'd0) && (hvictl_iid == 12'd9) && (hvictl_iprio != 8'd0)) begin
      v_sei_key = {1'b0, hvictl_iprio};
    end else begin
      v_sei_key = 9'd256;
    end
    v_sei_rank = v_rank9;

    // hvictl candidate: VTI=1 and IID != 9
    v_hvictl_valid = hvictl_vti && (hvictl_iid != 12'd9);
    v_hvictl_iid   = hvictl_iid;
    if (hvictl_iprio != 8'd0)
      v_hvictl_key = {1'b0, hvictl_iprio};
    else
      v_hvictl_key = hvictl_dpr ? 9'd256 : 9'd0;
    v_hvictl_rank = hvictl_dpr ? (v_rank9 == 6'd63 ? 6'd63 : v_rank9 + 6'd1)
                               : (v_rank9 == 6'd0 ? 6'd0 : v_rank9 - 6'd1);

    // other candidates when VTI = 0: vsip & vsie, not SEI
    v_other_cand  = vsip_v & vsie_v & IRQ_MASK & ~64'h0000_0000_0000_0200;
    v_other_iid   = pick_iid(v_other_cand);
    v_other_valid = !hvictl_vti && (v_other_iid != 12'hFFF);
    if (v_other_valid) begin
      v_other_key  = (irq_default_rank(6'(v_other_iid)) < v_rank9) ? 9'd0 : 9'd256;
      v_other_rank = irq_default_rank(6'(v_other_iid));
    end else begin
      v_other_key  = 9'd256;
      v_other_rank = 6'd63;
    end

    // Select the highest-priority candidate: lower key wins, then lower
    // default-priority rank (for the hvictl candidate the rank is derived
    // solely from DPR).
    v_found     = 1'b0;
    v_best_key  = 9'd256;
    v_best_rank = 6'd63;
    v_best_iid  = 12'hFFF;
    if (v_sei_valid) begin
      v_found = 1'b1; v_best_key = v_sei_key; v_best_rank = v_sei_rank; v_best_iid = 12'd9;
    end
    if (v_other_valid) begin
      if (!v_found || (v_other_key < v_best_key) ||
          ((v_other_key == v_best_key) && (v_other_rank < v_best_rank)))
      begin
        v_found = 1'b1; v_best_key = v_other_key; v_best_rank = v_other_rank;
        v_best_iid = v_other_iid;
      end
    end
    if (v_hvictl_valid) begin
      if (!v_found || (v_hvictl_key < v_best_key) ||
          ((v_hvictl_key == v_best_key) && (v_hvictl_rank < v_best_rank)))
      begin
        v_found = 1'b1; v_best_key = v_hvictl_key; v_best_rank = v_hvictl_rank;
        v_best_iid = v_hvictl_iid;
      end
    end

    vstopi_valid = v_found;
    vstopi_iid   = v_best_iid;

    // vstopi.IPRIO (Section 6.3.2/6.3.3): if IPRIOM=0 then 1; otherwise
    // 0 / 1..255 / 255 derived from the winner's priority number.
    if (!v_found)
      vstopi_iprio_sel = 9'd0;
    else if (!hvictl_ipriom)
      vstopi_iprio_sel = 9'd1;
    else if (v_best_key == 9'd0)
      vstopi_iprio_sel = 9'd0;
    else if (v_best_key >= 9'd256)
      vstopi_iprio_sel = 9'd255;
    else
      vstopi_iprio_sel = v_best_key;

    if (v_found)
      vstopi_val = ({52'h0, v_best_iid[11:0]} << 16) | {56'h0, vstopi_iprio_sel[7:0]};
    else
      vstopi_val = 64'h0;
  end

  // --------------------------------------------------------------------------
  // Access decode: base id, effective id, cursor range checks
  // --------------------------------------------------------------------------
  csr_id_t base_id, eff_id;
  logic    access_valid;
  logic    in_vs_alias;      // VS-mode supervisor CSR substitution active
  logic    sel_is_iprio;     // window select in 0x30-0x3F
  logic    sel_is_ext;       // window select in 0x70-0xFF
  logic [7:0]  eff_sel;      // selector used by the effective ireg CSR
  logic [8:0]  eff_sel9;

  always_comb begin
    base_id     = decode_csr(csr_addr);
    access_valid = csr_re || csr_we;
    in_vs_alias = 1'b0;
    eff_id      = base_id;
    if (is_VS && (base_id != ID_NONE)) begin
      eff_id      = vs_alias(base_id);
      in_vs_alias = (eff_id != base_id);
    end

    // selector and its 9-bit classification for the effective *ireg
    case (eff_id)
      ID_MIREG:   eff_sel9 = {1'b0, miselect_q};
      ID_SIREG:   eff_sel9 = siselect_q;
      ID_VSIREG:  eff_sel9 = vsiselect_q;
      default:    eff_sel9 = 9'd0;
    endcase
    eff_sel      = eff_sel9[7:0];
    sel_is_iprio = (eff_sel9 >= 9'h030) && (eff_sel9 <= 9'h03F);
    sel_is_ext   = (eff_sel9 >= 9'h070) && (eff_sel9 <= 9'h0FF);
  end

  // --------------------------------------------------------------------------
  // Exception decision
  // --------------------------------------------------------------------------
  logic [63:0] m_gate_mask, h_gate_mask; // bit60/59/58 masks applicable to this access
  logic [63:0] mstateen_bit;
  logic        exc_illegal_r, exc_virtual_r;
  logic        exc_final_illegal, exc_final_virtual;

  localparam logic [63:0] BIT60 = 64'h1000_0000_0000_0000;
  localparam logic [63:0] BIT59 = 64'h0800_0000_0000_0000;
  localparam logic [63:0] BIT58 = 64'h0400_0000_0000_0000;

  always_comb begin: exc_comb
    logic        feature_ok, xlen_ok, exists;
    logic        ro_write;
    logic        is_sireg, is_vsireg, is_mireg;
    logic        base_is_stop;   // stopei or vstopei (HS-qualified carve-out)
    logic        window_ext;     // ireg accessing IMSIC 0x70-0xFF state

    feature_ok = csr_feature_exists(base_id);
    xlen_ok    = !is_high_half(eff_id) || (cur_xlen64 == 1'b0);
    exists     = feature_ok && xlen_ok;

    is_mireg  = (eff_id == ID_MIREG);
    is_sireg  = (eff_id == ID_SIREG);
    is_vsireg = (eff_id == ID_VSIREG);
    base_is_stop = (base_id == ID_STOPEI) || (base_id == ID_VSTOPEI);
    window_ext   = (is_sireg || is_vsireg) && sel_is_ext;

    ro_write = csr_we && csr_read_only(eff_id);

    // State-enable classes applicable to this access (only when Smstateen
    // is implemented and we are below M-mode).
    m_gate_mask = 64'h0;
    h_gate_mask = 64'h0;
    case (base_id)
      ID_SISELECT, ID_VSISELECT: m_gate_mask = BIT60;
      ID_SIREG, ID_VSIREG: begin
        // the window CSR itself is under bit 60; the state it reaches may be
        // under bit 59 (supervisor iprio array) or bit 58 (IMSIC state)
        if (is_sireg && sel_is_iprio)      m_gate_mask = BIT60 | BIT59;
        else if (window_ext)                m_gate_mask = BIT60 | (HAS_IMSIC ? BIT58 : 64'h0);
        else                                m_gate_mask = BIT60;
      end
      ID_SIPH, ID_SIEH, ID_STOPI, ID_HIDELEGH, ID_HVIEN, ID_HVIENH,
      ID_HVIPH, ID_HVICTL, ID_HVIPRIO1, ID_HVIPRIO1H, ID_HVIPRIO2,
      ID_HVIPRIO2H, ID_VSIPH, ID_VSIEH, ID_VSTOPI: m_gate_mask = BIT59;
      ID_STOPEI, ID_VSTOPEI: m_gate_mask = BIT58;
      default: m_gate_mask = 64'h0;
    endcase

    // hstateen0 classes apply only to VS/VU accesses
    if (is_vm) begin
      case (base_id)
        ID_SISELECT, ID_VSISELECT: h_gate_mask = BIT60;
        ID_SIREG, ID_VSIREG: begin
          if (window_ext) h_gate_mask = BIT60 | (HAS_IMSIC ? BIT58 : 64'h0);
          else            h_gate_mask = BIT60;
        end
        ID_SIPH, ID_SIEH, ID_STOPI, ID_VSIPH, ID_VSIEH, ID_VSTOPI:
          h_gate_mask = BIT59;
        ID_STOPEI, ID_VSTOPEI: h_gate_mask = BIT58;
        default: h_gate_mask = 64'h0;
      endcase
    end

    exc_illegal_r = 1'b0;
    exc_virtual_r = 1'b0;

    if (base_id == ID_NONE) begin
      exc_illegal_r = 1'b1;
    end else if (priv == 2'b10) begin
      exc_illegal_r = 1'b1;
    end else if (!feature_ok) begin
      // Known AIA CSR whose feature is absent.
      // When the hart has no IMSIC, VS/VU-mode accesses to the IMSIC state
      // (stopei/vstopei) raise a virtual instruction exception (Section 2.5).
      if (is_vm && ((base_id == ID_STOPEI) || (base_id == ID_VSTOPEI)) && !HAS_IMSIC)
        exc_virtual_r = 1'b1;
      else
        exc_illegal_r = 1'b1;
    end else if (!xlen_ok) begin
      // RV32 high-half CSRs do not exist on RV64 ("raises an illegal
      // instruction exception as usual, not a virtual instruction exception")
      exc_illegal_r = 1'b1;
    end else begin
      // ---- special CSR-level virtual-instruction rules --------------------
      // Direct access to vsireg from VS/VU-mode, and to sireg from VU-mode
      // (Sections 2.3, 2.5).  mstateen0[60]=1 forces the virtual exception
      // "regardless of any other mstateen bits"; bit 60 = 0 overrides it to
      // an illegal-instruction trap.
      if ((is_VS || is_VU) && (base_id == ID_VSIREG)) begin
        if (HAS_SMSTATEEN && !mstateen0_q[60]) exc_illegal_r = 1'b1;
        else                                   exc_virtual_r = 1'b1;
      end else if (is_VU && (base_id == ID_SIREG)) begin
        if (HAS_SMSTATEEN && !mstateen0_q[60]) exc_illegal_r = 1'b1;
        else                                   exc_virtual_r = 1'b1;
      end else begin
        // ---- state-enable gating (Section 2.5) ---------------------------
        if (HAS_SMSTATEEN && !is_M) begin
          if ((mstateen0_q & m_gate_mask) != m_gate_mask) begin
            // A required mstateen0 bit is zero -> illegal instruction trap.
            // Exception: accesses to CSR stopei/vstopei are considered
            // HS-qualified unless (IMSIC, Smstateen, mstateen0[58]==0);
            // when it is not HS-qualified, a VS-mode access raises a virtual
            // instruction exception (Section 2.4).
            if (is_vm && base_is_stop && HAS_IMSIC)
              exc_virtual_r = 1'b1;
            else
              exc_illegal_r = 1'b1;
          end else if (is_vm && ((hstateen0_q & h_gate_mask) != h_gate_mask)) begin
            // hstateen0 bit zero while same mstateen0 bit is one -> virtual
            exc_virtual_r = 1'b1;
          end
        end

        // ---- hvictl.VTI effects on guest sip/sie accesses (Section 6.3.2)
        if (!exc_illegal_r && !exc_virtual_r && is_VS && hvictl_vti) begin
          if ((base_id == ID_SIE) || (base_id == ID_SIP) ||
              ((base_id == ID_SIEH) || (base_id == ID_SIPH))) begin
            exc_virtual_r = 1'b1;
          end else if (csr_we && ((base_id == ID_VSIP) || (base_id == ID_VSIPH))) begin
            exc_virtual_r = 1'b1;
          end
        end

        // ---- privilege checks by mode ------------------------------------
        if (!exc_illegal_r && !exc_virtual_r) begin
          if (is_M) begin
            // M-mode can access every existing AIA CSR (no state-enable gating)
          end else if (is_U && !virt) begin
            // U-mode: all AIA CSRs are S/H/M level
            exc_illegal_r = 1'b1;
          end else if (is_HS) begin
            if (is_m_csr(base_id)) exc_illegal_r = 1'b1;
            // S and H group CSRs accessible from HS-mode
          end else if (is_VS) begin
            if (is_m_csr(base_id))
              exc_illegal_r = 1'b1;               // M-level CSR from VS
            else if (is_s_csr(base_id))
              ;                                    // substituted VS state
            else if (is_vs_csr(base_id))
              ;                                    // direct VS CSR is allowed
            else
              exc_virtual_r = 1'b1;                // H-level hypervisor CSR
          end else if (is_VU) begin
            if (is_m_csr(base_id))
              exc_illegal_r = 1'b1;                // M-level CSR from VU
            else
              exc_virtual_r = 1'b1;                // S/H-level CSRs from VU
          end
        end

        // ---- AIA window selection rules (Sections 2.1-2.3) ----------------
        if (!exc_illegal_r && !exc_virtual_r) begin
          if (is_mireg) begin
            // miselect -> mireg (M-level only; misELECT is 8 bits: 0x00-0xFF)
            if ((eff_sel9 == 9'h000) || (eff_sel9 <= 9'h02F && eff_sel9 >= 9'h000)) begin
              exc_illegal_r = 1'b1;                // 0x00-0x2F reserved
            end else if ((eff_sel9 >= 9'h030) && (eff_sel9 <= 9'h03F)) begin
              // iprio array: on RV64 odd registers do not exist (Section 5.2.1)
              if (cur_xlen64 && eff_sel9[0]) exc_illegal_r = 1'b1;
            end else if ((eff_sel9 >= 9'h040) && (eff_sel9 <= 9'h06F)) begin
              exc_illegal_r = 1'b1;                // 0x40-0x6F reserved
            end else if ((eff_sel9 >= 9'h070) && (eff_sel9 <= 9'h0FF)) begin
              if (!HAS_IMSIC) exc_illegal_r = 1'b1;                 // 2.1
              else if (cur_xlen64 && imsic_sel_odd_missing(eff_sel, 1'b1))
                exc_illegal_r = 1'b1;                               // 3.8.3/3.8.4
            end
          end else if (is_sireg) begin
            // siselect -> sireg (HS/M-mode access to the supervisor window)
            if (eff_sel9 <= 9'h02F) begin
              exc_illegal_r = 1'b1;                // reserved
            end else if (eff_sel9 <= 9'h03F) begin
              if (cur_xlen64 && eff_sel9[0]) exc_illegal_r = 1'b1;  // iprio odd on RV64
            end else if (eff_sel9 <= 9'h06F) begin
              exc_illegal_r = 1'b1;                // reserved
            end else if (eff_sel9 <= 9'h0FF) begin
              if (!HAS_IMSIC) begin
                exc_illegal_r = 1'b1;              // 2.2 (not a virtual machine)
              end else if (is_HS && mvien_v[9]) begin
                exc_illegal_r = 1'b1;              // Section 5.3: S-mode explicit access
              end else if (cur_xlen64 && imsic_sel_odd_missing(eff_sel, 1'b1)) begin
                exc_illegal_r = 1'b1;
              end
            end else begin
              exc_illegal_r = 1'b1;                // 0x100-0x1FF reserved
            end
          end else if (is_vsireg) begin
            // vsiselect -> vsireg.  VS-mode reaches this through sireg.
            if (eff_sel9 <= 9'h02F) begin
              exc_illegal_r = 1'b1;                // reserved (2.3, all modes)
            end else if (eff_sel9 <= 9'h03F) begin
              if (is_VS) exc_virtual_r = 1'b1;     // inaccessible (2.3, 6.3.1)
              else       exc_illegal_r = 1'b1;
            end else if (eff_sel9 <= 9'h06F) begin
              exc_illegal_r = 1'b1;                // reserved
            end else if (eff_sel9 <= 9'h0FF) begin
              if (!vgein_valid) begin
                if (is_VS) exc_virtual_r = 1'b1;   // inaccessible at VS level (2.3)
                else       exc_illegal_r = 1'b1;   // inaccessible (2.3)
              end else if (cur_xlen64 && imsic_sel_odd_missing(eff_sel, 1'b1)) begin
                if (is_VS) exc_virtual_r = 1'b1;   // 3.8.3/3.8.4
                else       exc_illegal_r = 1'b1;
              end
            end else begin
              exc_illegal_r = 1'b1;                // 0x100-0x1FF reserved
            end
          end

          // Section 5.3: when mvien[9]=1, attempts from S-mode to explicitly
          // access the supervisor-level interrupt file raise an illegal
          // instruction exception (stopei, or sireg with siselect 0x70-0xFF).
          // The sireg case is handled above; stopei is handled here.
          if (!exc_illegal_r && !exc_virtual_r &&
              (base_id == ID_STOPEI) && is_HS && mvien_v[9]) begin
            exc_illegal_r = 1'b1;
          end

          // vgein validity for vstopei (Section 2.3).  vstopei exists only
          // with an IMSIC and a valid VGEIN; stopei (M/HS access) does not
          // depend on VGEIN, but VS-mode stopei (really vstopei) does.
          if (!exc_illegal_r && !exc_virtual_r &&
              ((base_id == ID_VSTOPEI) || (base_id == ID_STOPEI))) begin
            if (!vgein_valid) begin
              if (is_VS || is_VU) begin
                exc_virtual_r = 1'b1;
              end else if ((base_id == ID_VSTOPEI) || (eff_id == ID_VSTOPEI)) begin
                exc_illegal_r = 1'b1;
              end
            end
          end

          // writes to read-only topi CSRs (RISC-V CSR rules)
          if (!exc_illegal_r && !exc_virtual_r && ro_write)
            exc_illegal_r = 1'b1;
        end
      end
    end

    exc_final_illegal = exc_illegal_r;
    exc_final_virtual = exc_virtual_r && !exc_illegal_r;
  end

  assign csr_illegal = exc_final_illegal;
  assign csr_virtual = exc_final_virtual;

  // --------------------------------------------------------------------------
  // Read data
  // --------------------------------------------------------------------------
  logic [63:0] eff_ireg_rdata;

  always_comb begin
    case (eff_id)
      ID_MIREG:  eff_ireg_rdata = m_file_rdata;
      ID_SIREG:  eff_ireg_rdata = s_file_rdata;
      ID_VSIREG: eff_ireg_rdata = v_file_rdata;
      default:   eff_ireg_rdata = 64'h0;
    endcase
  end

  always_comb begin: read_mux
    logic [63:0] rd;
    rd = 64'h0;
    case (eff_id)
      ID_MISELECT:  rd = {56'h0, miselect_q};
      ID_SISELECT:  rd = {55'h0, siselect_q};
      ID_VSISELECT: rd = {55'h0, vsiselect_q};
      ID_MIREG:     rd = ((sel_is_iprio) ? 64'h0 : eff_ireg_rdata);
      ID_SIREG:     rd = ((sel_is_iprio) ? 64'h0 : eff_ireg_rdata);
      ID_VSIREG:    rd = eff_ireg_rdata;
      ID_MIE:       rd = mie_v;
      ID_MIP:       rd = mip_v;
      ID_MTOPEI:    rd = m_topei;
      ID_MTOPI:     rd = mtopi_val;
      ID_MIDELEG:   rd = mideleg_v;
      ID_MVIEN:     rd = mvien_v;
      ID_MVIP:      rd = mvip_v;
      ID_MIDELEGH:  rd = {32'h0, mideleg_v[63:32]};
      ID_MIEH:      rd = {32'h0, mie_v[63:32]};
      ID_MVIENH:    rd = {32'h0, mvien_v[63:32]};
      ID_MVIPH:     rd = {32'h0, mvip_v[63:32]};
      ID_MIPH:      rd = {32'h0, mip_v[63:32]};
      ID_MSTATEEN0: rd = mstateen0_q;
      ID_SIE:       rd = sie_v;
      ID_SIP:       rd = sip_v;
      ID_STOPEI:    rd = s_topei;
      ID_STOPI:     rd = stopi_val;
      ID_SIEH:      rd = {32'h0, sie_v[63:32]};
      ID_SIPH:      rd = {32'h0, sip_v[63:32]};
      ID_HIDELEG:   rd = hideleg_eff;
      ID_HVIEN:     rd = hvien_eff;
      ID_HVICTL:    rd = {32'h0, hvictl_q};
      ID_HVIP:      rd = hvip_eff;
      ID_HVIPRIO1:  rd = 64'h0;        // minimal implementation: read-only zero
      ID_HVIPRIO2:  rd = 64'h0;
      ID_VSIE:      rd = vsie_v;
      ID_VSIP:      rd = vsip_v;
      ID_VSTOPEI:   rd = v_topei;
      ID_VSTOPI:    rd = vstopi_val;
      ID_HIDELEGH:  rd = {32'h0, hideleg_eff[63:32]};
      ID_HVIENH:    rd = {32'h0, hvien_eff[63:32]};
      ID_HVIPH:     rd = {32'h0, hvip_eff[63:32]};
      ID_HVIPRIO1H: rd = 32'h0;
      ID_HVIPRIO2H: rd = 32'h0;
      ID_VSIEH:     rd = {32'h0, vsie_v[63:32]};
      ID_VSIPH:     rd = {32'h0, vsip_v[63:32]};
      ID_HSTATEEN0: rd = hstateen0_q;
      ID_MSTATEEN0H: rd = {32'h0, mstateen0_q[63:32]};
      ID_HSTATEEN0H: rd = {32'h0, hstateen0_q[63:32]};
      default:      rd = 64'h0;
    endcase
    csr_rdata = rd & lsw;
  end

  // --------------------------------------------------------------------------
  // Write logic
  // --------------------------------------------------------------------------
  logic [63:0] wd;       // write data masked to the current XLEN
  logic        wr_ok;    // a legal write happens this cycle

  always_comb begin
    wd    = csr_wdata & lsw;
    wr_ok = csr_we && !csr_illegal && !csr_virtual;
  end

  // Window writes are forwarded to the IMSIC files only for legal accesses
  always_comb begin
    m_file_we  = 1'b0;
    s_file_we  = 1'b0;
    v_file_we  = 1'b0;
    m_file_sel = miselect_q;
    s_file_sel = siselect_q[7:0];
    v_file_sel = vsiselect_q[7:0];
    m_claim    = 1'b0;
    s_claim    = 1'b0;
    v_claim    = 1'b0;
    if (wr_ok) begin
      case (eff_id)
        ID_MIREG: begin
          if (sel_is_ext && HAS_IMSIC && !sel_is_iprio) m_file_we = 1'b1;
        end
        ID_SIREG: begin
          if (sel_is_ext && HAS_IMSIC) s_file_we = 1'b1;
        end
        ID_VSIREG: begin
          if (sel_is_ext && HAS_IMSIC) v_file_we = 1'b1;
        end
        ID_MTOPEI: m_claim = 1'b1;
        ID_STOPEI: s_claim = 1'b1;
        ID_VSTOPEI: v_claim = 1'b1;
        default: ;
      endcase
    end
  end

  always_ff @(posedge clk or negedge rst_n) begin : seq_ff
    if (!rst_n) begin
      miselect_q    <= 8'h0;
      siselect_q    <= 9'h0;
      vsiselect_q   <= 9'h0;
      mie_q         <= 64'h0;
      mideleg_q     <= 64'h0;
      mvien_q       <= 64'h0;
      mvip_q        <= 64'h0;
      mip_sw_q      <= 64'h0;
      seip_sw_q     <= 1'b0;
      mvip_ssip_q   <= 1'b0;
      mvip_seip_q   <= 1'b0;
      sie_virt_q    <= 64'h0;
      hideleg_q     <= 64'h0;
      hvip_q        <= 64'h0;
      hvien_q       <= 64'h0;
      hvictl_q      <= 32'h0;
      vsie_virt_q   <= 64'h0;
      mstateen0_q   <= 64'h0;
      hstateen0_q   <= 64'h0;
    end else begin
      // ---- hardware event latches for software-writable pending bits ------
      mip_sw_q <= (mip_sw_q | (hw_set_i & MIP_SW_MASK)) & MIP_SW_MASK;

      if (wr_ok) begin
        case (eff_id)
          ID_MISELECT: miselect_q <= wd[7:0];
          ID_SISELECT: siselect_q <= wd[8:0];
          ID_VSISELECT: vsiselect_q <= wd[8:0];

          ID_MIE:  mie_q     <= (mie_q     & ~(IRQ_MASK & lsw))      | (wd & IRQ_MASK);
          ID_MIDELEG: mideleg_q <= (mideleg_q & ~(MIDELEG_MASK & lsw)) | (wd & MIDELEG_MASK);
          ID_MVIEN: mvien_q  <= (mvien_q  & ~(MVIEN_WR_MASK & lsw))  | (wd & MVIEN_WR_MASK);

          ID_MIP: begin
            // software-writable pending bits only (bits 7,9,11,12 are
            // read-only in mip; SEIP is written through sip/mvip)
            for (int i = 0; i < 64; i++) begin
              if (lsw[i] && MIP_SW_MASK[i]) mip_sw_q[i] <= wd[i];
            end
          end

          ID_MVIP: begin
            if (lsw[1]) begin
              if (mvien_v[1]) mvip_ssip_q <= wd[1];
              else            mip_sw_q[1] <= wd[1];       // alias of mip.SSIP
            end
            if (lsw[5]) mip_sw_q[5] <= wd[5];             // alias of mip.STIP
            if (lsw[9]) begin
              if (mvien_v[9]) mvip_seip_q <= wd[9];
              else            seip_sw_q   <= wd[9];       // software SEIP bit
            end
            for (int i = 13; i < 64; i++) begin
              if (lsw[i] && IRQ_BITS_GE13[i]) mvip_q[i] <= wd[i];
            end
          end

          ID_MIDELEGH: begin
            for (int i = 32; i < 64; i++) begin
              if (MIDELEG_MASK[i]) mideleg_q[i] <= wd[i-32];
            end
          end
          ID_MIEH: begin
            for (int i = 32; i < 64; i++) begin
              if (IRQ_MASK[i]) mie_q[i] <= wd[i-32];
            end
          end
          ID_MVIENH: begin
            for (int i = 32; i < 64; i++) begin
              if (MVIEN_WR_MASK[i]) mvien_q[i] <= wd[i-32];
            end
          end
          ID_MVIPH: begin
            for (int i = 32; i < 64; i++) begin
              if (IRQ_BITS_GE13[i]) mvip_q[i] <= wd[i-32];
            end
          end
          ID_MIPH: begin
            for (int i = 32; i < 64; i++) begin
              if (MIP_SW_MASK[i]) mip_sw_q[i] <= wd[i-32];
            end
          end

          ID_MSTATEEN0:
            mstateen0_q <= (mstateen0_q & ~(MSTATEEN_WMASK & lsw)) | (wd & MSTATEEN_WMASK);

          ID_SIE: begin
            for (int i = 0; i < 64; i++) begin
              if (lsw[i]) begin
                if (mideleg_v[i])      mie_q[i] <= wd[i];
                else if (mvien_v[i])   sie_virt_q[i] <= wd[i];
              end
            end
          end
          ID_SIP: begin
            for (int i = 0; i < 64; i++) begin
              if (lsw[i]) begin
                if (mideleg_v[i]) begin
                  if (i == 1) mip_sw_q[1] <= wd[i];
                  else if (i == 9) begin
                    if (!mvien_v[9]) seip_sw_q <= wd[i];
                  end else if (i == 5 || i == 12 || i == 3 || i == 7 || i == 11) begin
                    // read-only in sip
                  end else if (MIP_SW_MASK[i]) mip_sw_q[i] <= wd[i];
                end else if (mvien_v[i] && IRQ_BITS_GE13[i]) begin
                  mvip_q[i] <= wd[i];      // alias of mvip[n]
                end
              end
            end
          end
          ID_SIEH: begin
            for (int i = 32; i < 64; i++) begin
              if (mideleg_v[i])      mie_q[i] <= wd[i-32];
              else if (mvien_v[i])   sie_virt_q[i] <= wd[i-32];
            end
          end
          ID_SIPH: begin
            for (int i = 32; i < 64; i++) begin
              if (mideleg_v[i]) begin
                if (MIP_SW_MASK[i]) mip_sw_q[i] <= wd[i-32];
              end else if (mvien_v[i] && IRQ_BITS_GE13[i]) begin
                mvip_q[i] <= wd[i-32];
              end
            end
          end

          ID_HIDELEG:
            hideleg_q <= (hideleg_q & ~(hideleg_wmask & lsw)) | (wd & hideleg_wmask);
          ID_HVIEN:
            hvien_q <= (hvien_q & ~(HVIEN_WR_MASK & lsw)) | (wd & HVIEN_WR_MASK);
          ID_HVIP:
            hvip_q <= (hvip_q & ~(HVIP_WR_MASK & lsw)) | (wd & HVIP_WR_MASK);
          ID_HVICTL:
            hvictl_q <= (hvictl_q & ~HVICTL_WMASK) | (wd[31:0] & HVICTL_WMASK);
          ID_HVIPRIO1, ID_HVIPRIO2: ;
          ID_HSTATEEN0:
            hstateen0_q <= (hstateen0_q & ~(HSTATEEN_WMASK & lsw)) | (wd & HSTATEEN_WMASK);
          ID_MSTATEEN0H: begin
            // upper 32 bits of mstateen0 (bits 63:32; bits 60,59,58 live here)
            for (int i = 32; i < 64; i++) begin
              if (MSTATEEN_WMASK[i]) mstateen0_q[i] <= wd[i-32];
            end
          end
          ID_HSTATEEN0H: begin
            for (int i = 32; i < 64; i++) begin
              if (HSTATEEN_WMASK[i]) hstateen0_q[i] <= wd[i-32];
            end
          end

          ID_VSIE: begin
            for (int i = 0; i < 64; i++) begin
              if (lsw[i]) begin
                if (i >= 13) begin
                  if (hideleg_eff[i]) begin
                    if (mideleg_v[i])    mie_q[i] <= wd[i];
                    else if (mvien_v[i]) sie_virt_q[i] <= wd[i];
                  end else if (hvien_eff[i]) begin
                    vsie_virt_q[i] <= wd[i];
                  end
                end else if ((i == 1) || (i == 5) || (i == 9) || (i == 12)) begin
                  if (mideleg_v[i])    mie_q[i] <= wd[i];
                  else if (mvien_v[i]) sie_virt_q[i] <= wd[i];
                end
              end
            end
          end
          ID_VSIP: begin
            for (int i = 0; i < 64; i++) begin
              if (lsw[i]) begin
                if (i >= 13) begin
                  if (hideleg_eff[i]) begin
                    if (mideleg_v[i]) begin
                      if (MIP_SW_MASK[i]) mip_sw_q[i] <= wd[i];
                    end else if (mvien_v[i] && IRQ_BITS_GE13[i]) begin
                      mvip_q[i] <= wd[i];
                    end
                  end else if (hvien_eff[i]) begin
                    hvip_q[i] <= wd[i];
                  end
                end else if ((i == 1) || (i == 5) || (i == 9) || (i == 12)) begin
                  if (mideleg_v[i]) begin
                    if (i == 1) mip_sw_q[1] <= wd[i];
                    else if (i == 9) begin
                      if (!mvien_v[9]) seip_sw_q <= wd[i];
                    end else if (MIP_SW_MASK[i]) mip_sw_q[i] <= wd[i];
                  end else if (mvien_v[i] && IRQ_BITS_GE13[i]) begin
                    mvip_q[i] <= wd[i];
                  end
                end
              end
            end
          end
          ID_VSIEH: begin
            for (int i = 32; i < 64; i++) begin
              if (hideleg_eff[i]) begin
                if (mideleg_v[i])    mie_q[i] <= wd[i-32];
                else if (mvien_v[i]) sie_virt_q[i] <= wd[i-32];
              end else if (hvien_eff[i]) begin
                vsie_virt_q[i] <= wd[i-32];
              end
            end
          end
          ID_VSIPH: begin
            for (int i = 32; i < 64; i++) begin
              if (hideleg_eff[i]) begin
                if (mideleg_v[i]) begin
                  if (MIP_SW_MASK[i]) mip_sw_q[i] <= wd[i-32];
                end else if (mvien_v[i] && IRQ_BITS_GE13[i]) begin
                  mvip_q[i] <= wd[i-32];
                end
              end else if (hvien_eff[i]) begin
                hvip_q[i] <= wd[i-32];
              end
            end
          end

          ID_HIDELEGH: begin
            for (int i = 32; i < 64; i++) begin
              if (hideleg_wmask[i]) hideleg_q[i] <= wd[i-32];
            end
          end
          ID_HVIENH: begin
            for (int i = 32; i < 64; i++) begin
              if (HVIEN_WR_MASK[i]) hvien_q[i] <= wd[i-32];
            end
          end
          ID_HVIPH: begin
            for (int i = 32; i < 64; i++) begin
              if (HVIP_WR_MASK[i]) hvip_q[i] <= wd[i-32];
            end
          end
          ID_HVIPRIO1H, ID_HVIPRIO2H: ;

          default: ;
        endcase
      end
    end
  end

  // --------------------------------------------------------------------------
  // Outputs
  // --------------------------------------------------------------------------
  assign mip_o     = mip_v;
  assign mie_o     = mie_v;
  assign mideleg_o = mideleg_v;
  assign mvien_o   = mvien_v;
  assign mvip_o    = mvip_v;
  assign sie_o     = sie_v;
  assign sip_o     = sip_v;
  assign vsie_o    = vsie_v;
  assign vsip_o    = vsip_v;

  assign mtopi_o  = mtopi_val & lsw;
  assign stopi_o  = stopi_val & lsw;
  assign vstopi_o = vstopi_val & lsw;

  assign irq_m_pending_o  = (mtopi_val != 64'h0);
  assign irq_s_pending_o  = (stopi_val != 64'h0);
  assign irq_vs_pending_o = (vstopi_val != 64'h0);

endmodule
