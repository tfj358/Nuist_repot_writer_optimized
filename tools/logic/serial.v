// Rising-edge functional model. CLR_n is asynchronous. All stage enables use pre-edge signals.
module source8(input clk,clear,input [7:0] data,output reg [3:0] addr,output bit_in);
  assign bit_in = data[addr[2:0]];
  always @(posedge clk or posedge clear)
    if(clear) addr <= 0;
    else addr <= addr + 1'b1;
endmodule

module detect101(input clk,clear,bit_in,output reg [1:0] state,output hit);
  wire j0 = bit_in;
  wire k0 = ~bit_in;
  wire j1 = state[0] & ~bit_in;
  wire k1 = state[0] ~^ bit_in;
  assign hit = bit_in & state[1] & ~state[0];
  always @(posedge clk or posedge clear)
    if(clear) state <= 0;
    else begin
      state[0] <= (j0 & ~state[0]) | (~k0 & state[0]);
      state[1] <= (j1 & ~state[1]) | (~k1 & state[1]);
    end
endmodule

module bcd_pair(input clk,clear,hit,output reg [3:0] tens,units);
  always @(posedge clk or posedge clear)
    if(clear) begin tens <= 0; units <= 0; end
    else if(hit) begin
      units <= (units == 9) ? 0 : units + 1'b1;
      if(units == 9) tens <= (tens == 9) ? 0 : tens + 1'b1;
    end
endmodule
