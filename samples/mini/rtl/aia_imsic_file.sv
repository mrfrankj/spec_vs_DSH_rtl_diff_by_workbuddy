// ============================================================================
// aia_imsic_file.sv
//
// Minimal model of one IMSIC interrupt file (AIA Chapter 3, Sections 3.8-3.10).
// It exists so that the Chapter 2 indirect windows (*iselect / *ireg) and the
// *topei CSRs have real state to operate on.  Only the subset reachable from
// the Chapter 2 CSRs is modelled:
//   - 0x70 eidelivery   (WARL, values 0 and 1 only)
//   - 0x72 eithreshold  (WLRL, 0..NUM_IDS, 0 = no threshold)
//   - 0x80-0xBF eip0..eip63  (pending bits)
//   - 0xC0-0xFF eie0..eie63  (enable bits)
//   - topei value: highest-priority (lowest identity) pending+enabled
//     interrupt below the threshold, format {IID[26:16], IPRIO[10:0]}
//     (AIA Section 3.9).  Identity 0 is not implemented.
//
// Register addressing follows Section 3.7/3.8 for both RV32 and RV64 access:
//   RV32: register k (0..63) covers identities k*32 .. k*32+31
//   RV64: odd registers do not exist (parent raises the exception);
//         even register k covers identities k*32 .. k*32+63
// ============================================================================
module aia_imsic_file #(
  parameter int unsigned NUM_IDS = 63   // implemented external interrupt identities 1..NUM_IDS
) (
  input  logic        clk,
  input  logic        rst_n,
  // Indirect register access through *iselect / *ireg.  The parent has
  // already validated the select value (IMSIC present, VGEIN valid, etc.).
  input  logic        sel_we,
  input  logic [7:0]  sel,
  input  logic        xlen64,
  input  logic [63:0] wdata,
  output logic [63:0] rdata,
  // *topei CSR
  output logic [63:0] topei,
  input  logic        claim,       // write to *topei: clear pending bit of current topei IID
  // Interrupt signal to the hart (MEIP / SEIP source)
  output logic        irq
);

  localparam logic [63:0] ID_MASK = (NUM_IDS >= 63) ? 64'hFFFF_FFFF_FFFF_FFFE
                                                    : ((64'h1 << (NUM_IDS + 1)) - 64'h2);

  logic        eidelivery_q;
  logic [5:0]  eithreshold_q;
  logic [63:0] eip_q;
  logic [63:0] eie_q;

  // --------------------------------------------------------------------------
  // Top interrupt value (lowest pending+enabled identity below threshold)
  // --------------------------------------------------------------------------
  logic [63:0] topei_comb;
  logic [63:0] topei_mask;

  always_comb begin
    // identities P and higher do not contribute when eithreshold != 0
    topei_mask = (eithreshold_q == 6'd0) ? ID_MASK
                                         : (ID_MASK & ((64'h1 << eithreshold_q) - 64'h1));
    topei_comb = 64'h0;
    for (int i = NUM_IDS; i >= 1; i--) begin
      if (eip_q[i] && eie_q[i] && topei_mask[i])
        topei_comb = (64'(i) << 16) | 64'(i);
    end
  end

  assign topei = topei_comb;
  assign irq   = eidelivery_q && (topei_comb != 64'h0);

  // --------------------------------------------------------------------------
  // Indirect register decode
  // --------------------------------------------------------------------------
  logic        is_eip, is_eie;
  logic [5:0]  reg_k;       // register index k = sel - 0x80 (eip) or sel - 0xC0 (eie)
  logic [11:0] base_id;     // identity base = k * 32
  logic [63:0] shifted;
  logic        in_range;    // base_id < 64

  assign is_eip   = (sel >= 8'h80) && (sel <= 8'hBF);
  assign is_eie   = (sel >= 8'hC0) && (sel <= 8'hFF);
  assign reg_k    = sel[5:0];
  assign base_id  = {reg_k, 5'b00000};
  assign in_range = (base_id < 12'd64);
  assign shifted  = is_eip ? eip_q : eie_q;

  // Combinational read of the selected register
  always_comb begin
    rdata = 64'h0;
    if (sel == 8'h70) begin
      rdata = {63'h0, eidelivery_q};
    end else if (sel == 8'h72) begin
      rdata = {58'h0, eithreshold_q};
    end else if ((is_eip || is_eie) && in_range) begin
      if (xlen64)
        rdata = shifted >> base_id[5:0];
      else
        rdata = {32'h0, shifted[base_id[5:0] +: 32]};
    end else begin
      rdata = 64'h0;  // 0x71, 0x73-0x7F, and identities >= 64: read zero
    end
  end

  // Write mask / data for eip / eie updates
  logic [63:0] write_mask;
  logic [63:0] write_data;
  always_comb begin
    write_mask = 64'h0;
    write_data = 64'h0;
    if (in_range) begin
      if (xlen64) begin
        write_mask = ID_MASK << base_id[5:0];
        write_data = wdata << base_id[5:0];
      end else begin
        write_mask = (64'h0000_0000_FFFF_FFFF << base_id[5:0]) & ID_MASK;
        write_data = (wdata << base_id[5:0]);
      end
    end
  end

  // --------------------------------------------------------------------------
  // State update
  // --------------------------------------------------------------------------
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      eidelivery_q   <= 1'b0;
      eithreshold_q  <= 6'd0;
      eip_q          <= 64'h0;
      eie_q          <= 64'h0;
    end else begin
      // Claim from a write to *topei: clear pending bit of the reported IID.
      if (claim) begin
        for (int i = 1; i <= NUM_IDS; i++) begin
          if (topei_comb[26:16] == 12'(i))
            eip_q[i] <= 1'b0;
        end
      end

      if (sel_we) begin
        if (sel == 8'h70) begin
          // eidelivery: WARL supporting 0 and 1 (0x40000000 not supported)
          eidelivery_q <= (wdata == 64'h1);
        end else if (sel == 8'h72) begin
          // eithreshold: WLRL values 0..NUM_IDS; clamp illegal writes
          if (wdata > 64'(NUM_IDS))
            eithreshold_q <= 6'(NUM_IDS);
          else
            eithreshold_q <= wdata[5:0];
        end else if (is_eip) begin
          eip_q <= (eip_q & ~write_mask) | (write_data & write_mask);
        end else if (is_eie) begin
          eie_q <= (eie_q & ~write_mask) | (write_data & write_mask);
        end
      end
    end
  end

endmodule
