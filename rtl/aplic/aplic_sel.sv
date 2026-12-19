// aplic_sel.sv
// Interrupt Selection Module. Total sources N=1024; index 0 reserved. All per-source buses [N-1:0].
// See Trace_md/TRACE_MD_COMPLIANCE_REPORT.md.

module aplic_sel #(
    parameter int INTP_SRC_NUM = 1024,  // N = total interrupt sources; index 0 reserved
    parameter int INTP_REG     = INTP_SRC_NUM / 32 + ((INTP_SRC_NUM % 32) != 0),
    parameter int HARTS_NUM    = 2,
    parameter int IMSIC_EIID   = 2048,
    parameter bit IS_M_DOMAIN  = 1
) (
    input  logic                           clk_i,
    input  logic                           rstn_i,
    
    input  logic [INTP_REG-1:0][31:0]      ip_i,
    input  logic [INTP_REG-1:0][31:0]      ie_i,
    input  logic                           domaincfg_ie_i,
    
    // Source/target [N-1:0]; index 0 reserved; indices 1..1023 = source 1..1023
    input  logic [INTP_SRC_NUM-1:0]        sourcecfg_d_i,
    input  logic [INTP_SRC_NUM-1:0][2:0]   sourcecfg_sm_i,
    input  logic [INTP_SRC_NUM-1:0][13:0]  target_hart_idx_i,
    input  logic [INTP_SRC_NUM-1:0][5:0]   target_guest_idx_i,
    input  logic [INTP_SRC_NUM-1:0][10:0] target_eiid_i,
    
    input  logic [31:0]                    msiaddrcfg_i,
    input  logic [31:0]                    msiaddrcfgh_i,
    input  logic                           genmsi_valid_i,
    input  logic [16:0]                    genmsi_hart_idx_i,
    input  logic [10:0]                    genmsi_eiid_i,
    
    output logic                           msi_req_o,
    output logic [63:0]                    msi_addr_o,
    output logic [31:0]                    msi_data_o,
    output logic                           msi_valid_o,
    input  logic                           msi_ready_i,
    output logic [INTP_SRC_NUM-1:0]        msi_clear_o
);

    // All per-source arrays [N-1:0]; index 0 reserved
    logic [INTP_SRC_NUM-1:0]   ip, ie, ip_ie_enabled, active_ip;
    logic [INTP_SRC_NUM-1:0]   valid_source, selected_ip, selected_ip_reg;

    genvar k;
    generate
        for (k = 0; k < INTP_SRC_NUM; k++) begin : gen_unpack
            assign ip[k] = ip_i[k/32][k%32];
            assign ie[k] = ie_i[k/32][k%32];
        end
    endgenerate

    assign ip_ie_enabled = ip & ie & {INTP_SRC_NUM{domaincfg_ie_i}};

    assign valid_source[0] = 1'b0;  // index 0 reserved
    generate
        for (genvar i = 1; i < INTP_SRC_NUM; i++) begin : gen_valid_source
            assign valid_source[i] = (sourcecfg_sm_i[i] != 3'd0) && !sourcecfg_d_i[i];
        end
    endgenerate

    assign active_ip[0] = 1'b0;
    generate
        for (genvar i = 1; i < INTP_SRC_NUM; i++) begin : gen_active
            assign active_ip[i] = ip_ie_enabled[i] & valid_source[i];
        end
    endgenerate

    // Priority: lowest index (source 1) wins
    always_comb begin
        selected_ip = '0;
        for (int i = 1; i < INTP_SRC_NUM; i++) begin
            if (active_ip[i]) begin
                selected_ip[i] = 1'b1;
                break;
            end
        end
    end
    
    logic [63:0] msi_addr;
    logic [31:0] msi_data;
    logic        msi_genmsi;
    
    always_comb begin
        if (genmsi_valid_i) begin
            msi_genmsi = 1'b1;
            // fix (F-4): (base_ppn | hart<<7 | guest) << 12, base_ppn = {msiaddrcfgh[11:0], msiaddrcfg}
            msi_addr = ({20'h0, msiaddrcfgh_i[11:0], msiaddrcfg_i} | (64'(genmsi_hart_idx_i) << 7)) << 12;
            msi_data = {20'h0, genmsi_eiid_i};
        end else if (|selected_ip) begin
            automatic int src_idx = 1;  // portability (F-0): declaration first, automatic lifetime
            msi_genmsi = 1'b0;
            for (int i = 1; i < INTP_SRC_NUM; i++) begin
                if (selected_ip[i]) begin
                    src_idx = i;
                    break;
                end
            end
            // fix (F-4): (base_ppn | hart<<7 | guest) << 12; guest index only in S domains
            if (IS_M_DOMAIN)
                msi_addr = ({20'h0, msiaddrcfgh_i[11:0], msiaddrcfg_i} | (64'(target_hart_idx_i[src_idx]) << 7)) << 12;
            else
                msi_addr = ({20'h0, msiaddrcfgh_i[11:0], msiaddrcfg_i} | (64'(target_hart_idx_i[src_idx]) << 7) | 64'(target_guest_idx_i[src_idx])) << 12;
            msi_data = {20'h0, target_eiid_i[src_idx]};
        end else begin
            msi_genmsi = 1'b0;
            msi_addr = '0;
            msi_data = '0;
        end
    end
    
    typedef enum logic [1:0] { IDLE, SEND, WAIT } msi_state_e;
    msi_state_e msi_state, msi_state_next;
    logic [63:0] msi_addr_reg;
    logic [31:0] msi_data_reg;
    logic        msi_genmsi_reg;
    
    always_ff @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) begin
            msi_state <= IDLE;
            msi_addr_reg <= '0;
            msi_data_reg <= '0;
            msi_genmsi_reg <= 1'b0;
            selected_ip_reg <= '0;
        end else begin
            msi_state <= msi_state_next;
            if (msi_state == IDLE && (genmsi_valid_i || |selected_ip)) begin
                msi_addr_reg <= msi_addr;
                msi_data_reg <= msi_data;
                msi_genmsi_reg <= msi_genmsi;
                selected_ip_reg <= selected_ip;
            end
        end
    end
    
    always_comb begin
        msi_state_next = msi_state;
        msi_req_o = 1'b0;
        msi_valid_o = 1'b0;
        msi_clear_o = '0;  // [N-1:0]; index 0 reserved
        case (msi_state)
            IDLE: if (genmsi_valid_i || |selected_ip) msi_state_next = SEND;
            SEND: begin
                msi_req_o = 1'b1;
                msi_valid_o = 1'b1;
                if (msi_ready_i) begin
                    msi_state_next = WAIT;
                    if (!msi_genmsi_reg) msi_clear_o = selected_ip_reg;
                end
            end
            WAIT: msi_state_next = IDLE;
        endcase
    end
    
    assign msi_addr_o = msi_addr_reg;
    assign msi_data_o = msi_data_reg;

endmodule
