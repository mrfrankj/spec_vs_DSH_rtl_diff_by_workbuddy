// msi_fifo.sv
// Simple FIFO for MSI address and data
// Separate FIFOs for AW and W channels

module msi_fifo #(
    parameter int DEPTH = 4,
    parameter int WIDTH = 64
) (
    input  logic                clk_i,
    input  logic                rstn_i,
    
    // Write interface
    input  logic                wr_en_i,
    input  logic [WIDTH-1:0]    wr_data_i,
    output logic                full_o,
    
    // Read interface
    input  logic                rd_en_i,
    output logic [WIDTH-1:0]    rd_data_o,
    output logic                empty_o,
    output logic                valid_o
);

    logic [DEPTH-1:0][WIDTH-1:0] mem;
    logic [$clog2(DEPTH):0]      wr_ptr, rd_ptr;
    logic [$clog2(DEPTH):0]      count;
    
    always_ff @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) begin
            wr_ptr <= '0;
            rd_ptr <= '0;
            count  <= '0;
            mem    <= '0;
        end else begin
            if (wr_en_i && !full_o) begin
                mem[wr_ptr[$clog2(DEPTH)-1:0]] <= wr_data_i;
                wr_ptr <= wr_ptr + 1;
                count  <= count + 1;
            end
            
            if (rd_en_i && !empty_o) begin
                rd_ptr <= rd_ptr + 1;
                count  <= count - 1;
            end
        end
    end
    
    assign full_o  = (count == DEPTH);
    assign empty_o = (count == 0);
    assign valid_o = !empty_o;
    assign rd_data_o = mem[rd_ptr[$clog2(DEPTH)-1:0]];

endmodule
