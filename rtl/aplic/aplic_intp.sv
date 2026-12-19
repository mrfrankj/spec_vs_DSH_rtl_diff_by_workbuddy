// aplic_intp.sv
// Interrupt Processing Module. Total sources N=1024; index 0 reserved (ip[0]=0). RTL index N = spec source N.
// All per-source buses use [N-1:0] = [1023:0]. Valid sources 1..1023. Trace_md: clear via in_clrip/clripnum.

module aplic_intp #(
    parameter int INTP_SRC_NUM = 1024,  // N = total interrupt sources; index 0 reserved
    parameter int INTP_REG     = INTP_SRC_NUM / 32 + ((INTP_SRC_NUM % 32) != 0)
) (
    input  logic                           clk_i,
    input  logic                           rstn_i,
    
    // External interrupt sources [N-1:0]; index 0 reserved (unused), indices 1..1023 = source 1..1023
    input  logic [INTP_SRC_NUM-1:0]        aplic_intp_src_i,
    
    // Source configuration [N-1:0]; index 0 reserved; indices 1..1023 = source 1..1023
    input  logic [INTP_SRC_NUM-1:0][2:0]   sourcecfg_sm_i,
    input  logic [INTP_SRC_NUM-1:0]        sourcecfg_inverted_i,
    
    // Register control (bit 0 = index 0 reserved; bits 1..1023 = source 1..1023)
    input  logic [INTP_REG-1:0][31:0]      setip_i,
    input  logic [INTP_SRC_NUM-1:0]        setipnum_i,
    input  logic [INTP_REG-1:0][31:0]      clrip_i,
    input  logic [INTP_SRC_NUM-1:0]        clripnum_i,
    input  logic [INTP_SRC_NUM-1:0]        msi_clear_i,
    
    // Output: IP in register format (bit 0 = index 0 reserved, bits 1..1023 = source 1..1023)
    output logic [INTP_REG-1:0][31:0]      ip_o,
    output logic [INTP_REG-1:0][31:0]       raw_input_o
);

    // All per-source arrays [N-1:0]; index 0 reserved
    logic [INTP_SRC_NUM-1:0]    corrected_input;
    logic [INTP_SRC_NUM-1:0]    ip, ip_next, ip_set, ip_clear;
    logic [INTP_SRC_NUM-1:0]    edge_detect, level_detect, prev_corrected_input;

    genvar i;
    generate
        for (i = 1; i < INTP_SRC_NUM; i++) begin : gen_corrected_input
            assign corrected_input[i] = aplic_intp_src_i[i] ^ sourcecfg_inverted_i[i];
        end
    endgenerate
    assign corrected_input[0] = 1'b0;  // index 0 reserved
    
    always_ff @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) prev_corrected_input <= '0;
        else         prev_corrected_input <= corrected_input;
    end
    
    assign edge_detect[0] = 1'b0;  // index 0 reserved
    generate
        for (i = 1; i < INTP_SRC_NUM; i++) begin : gen_edge_detect
            // fix (F-7): level1/level0 also detect the transition to the active level (modes 6/7)
            assign edge_detect[i] = (sourcecfg_sm_i[i] == 3'd4 || sourcecfg_sm_i[i] == 3'd6) ?
                (corrected_input[i] & ~prev_corrected_input[i]) :
                (sourcecfg_sm_i[i] == 3'd5 || sourcecfg_sm_i[i] == 3'd7) ? (~corrected_input[i] & prev_corrected_input[i]) : 1'b0;
        end
    endgenerate

    assign level_detect[0] = 1'b0;  // index 0 reserved
    generate
        for (i = 1; i < INTP_SRC_NUM; i++) begin : gen_level_detect
            assign level_detect[i] = (sourcecfg_sm_i[i] == 3'd6) ? corrected_input[i] :
                (sourcecfg_sm_i[i] == 3'd7) ? ~corrected_input[i] : 1'b0;
        end
    endgenerate

    // Set/clear: index 0 reserved; indices 1..1023 from setip/clrip/setipnum/clripnum/msi_clear
    assign ip_set[0]   = 1'b0;
    assign ip_clear[0] = 1'b0;
    generate
        for (i = 1; i < INTP_SRC_NUM; i++) begin : gen_set_clear
            assign ip_set[i]   = setip_i[i/32][i%32] | setipnum_i[i];
            assign ip_clear[i] = clrip_i[i/32][i%32] | clripnum_i[i] | msi_clear_i[i];
        end
    endgenerate

    assign ip_next[0] = 1'b0;
    generate
        for (i = 1; i < INTP_SRC_NUM; i++) begin : gen_ip_logic
            always_comb begin
                ip_next[i] = ip[i];
                case (sourcecfg_sm_i[i])
                    3'd0:   ip_next[i] = 1'b0;
                    3'd1:   ip_next[i] = ip_set[i] ? 1'b1 : (ip_clear[i] ? 1'b0 : ip[i]);
                    3'd4,3'd5: ip_next[i] = (edge_detect[i] || ip_set[i]) ? 1'b1 : (ip_clear[i] ? 1'b0 : ip[i]);
                    3'd6,3'd7: ip_next[i] = (level_detect[i] && (edge_detect[i] || ip_set[i])) ? 1'b1 : (ip_clear[i] || !level_detect[i] ? 1'b0 : ip[i]);
                    default: ip_next[i] = ip[i];
                endcase
            end
        end
    endgenerate
    
    always_ff @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) ip <= '0;
        else         ip <= ip_next;
    end
    
    // Pack ip[N-1:0] to register format (bit k = ip[k]; index 0 reserved)
    generate
        for (i = 0; i < INTP_REG; i++) begin : gen_ip_pack
            for (genvar j = 0; j < 32; j++) begin : gen_ip_bit  // portability (F-0): genvar
                localparam int k = i * 32 + j;
                assign ip_o[i][j] = (k < INTP_SRC_NUM) ? ip[k] : 1'b0;
            end
        end
    endgenerate

    generate
        for (i = 0; i < INTP_REG; i++) begin : gen_raw_pack
            for (genvar j = 0; j < 32; j++) begin : gen_raw_bit  // portability (F-0): genvar
                localparam int k = i * 32 + j;
                assign raw_input_o[i][j] = (k < INTP_SRC_NUM) ? (k == 0 ? 1'b0 : aplic_intp_src_i[k]) : 1'b0;
            end
        end
    endgenerate

endmodule
