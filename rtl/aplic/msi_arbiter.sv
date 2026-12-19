// msi_arbiter.sv
// MSI Output Arbiter
// Arbitrates MSI requests from multiple domains with priority: genmsi > msi, M > S[low] > S[high]

module msi_arbiter #(
    parameter int S_DOMAIN_NUM = 2
) (
    input  logic                           clk_i,
    input  logic                           rstn_i,
    
    // M domain MSI interface
    input  logic                           m_msi_req_i,
    input  logic [63:0]                    m_msi_addr_i,
    input  logic [31:0]                    m_msi_data_i,
    input  logic                           m_msi_valid_i,
    output logic                           m_msi_ready_o,
    
    // S domain MSI interfaces
    input  logic [S_DOMAIN_NUM-1:0]        s_msi_req_i,
    input  logic [S_DOMAIN_NUM-1:0][63:0]  s_msi_addr_i,
    input  logic [S_DOMAIN_NUM-1:0][31:0]  s_msi_data_i,
    input  logic [S_DOMAIN_NUM-1:0]       s_msi_valid_i,
    output logic [S_DOMAIN_NUM-1:0]       s_msi_ready_o,
    
    // Output MSI interface
    output logic                           msi_req_o,
    output logic [63:0]                   msi_addr_o,
    output logic [31:0]                   msi_data_o,
    output logic                          msi_valid_o,
    input  logic                          msi_ready_i
);

    // Priority encoding: M domain has highest priority, then S domains in order
    logic [S_DOMAIN_NUM:0]                 req_valid;  // [0] = M, [1:S_DOMAIN_NUM] = S domains
    logic [S_DOMAIN_NUM:0][63:0]           req_addr;
    logic [S_DOMAIN_NUM:0][31:0]           req_data;
    logic [$clog2(S_DOMAIN_NUM+1):0]       selected_idx;
    
    assign req_valid[0] = m_msi_req_i && m_msi_valid_i;
    assign req_addr[0]  = m_msi_addr_i;
    assign req_data[0]  = m_msi_data_i;
    
    generate
        for (genvar i = 0; i < S_DOMAIN_NUM; i++) begin : gen_s_domain
            assign req_valid[i+1] = s_msi_req_i[i] && s_msi_valid_i[i];
            assign req_addr[i+1]  = s_msi_addr_i[i];
            assign req_data[i+1]  = s_msi_data_i[i];
        end
    endgenerate
    
    // Priority encoder: select lowest index with valid request
    always_comb begin
        selected_idx = S_DOMAIN_NUM + 1; // Invalid
        for (int i = 0; i <= S_DOMAIN_NUM; i++) begin
            if (req_valid[i]) begin
                selected_idx = i;
                break;
            end
        end
    end
    
    // Output selection
    always_comb begin
        msi_req_o = 1'b0;
        msi_addr_o = '0;
        msi_data_o = '0;
        msi_valid_o = 1'b0;
        m_msi_ready_o = 1'b0;
        s_msi_ready_o = '0;
        
        if (selected_idx <= S_DOMAIN_NUM) begin
            msi_req_o = 1'b1;
            msi_addr_o = req_addr[selected_idx];
            msi_data_o = req_data[selected_idx];
            msi_valid_o = 1'b1;
            
            if (selected_idx == 0) begin
                m_msi_ready_o = msi_ready_i;
            end else begin
                s_msi_ready_o[selected_idx-1] = msi_ready_i;
            end
        end
    end

endmodule
