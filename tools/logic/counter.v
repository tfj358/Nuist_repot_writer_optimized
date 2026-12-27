`timescale 1ns/1ps
// Equivalent logic models. Inputs stable before active edges.
// No device delays; never assert preset and clear together.
module d74(input cp, rn, input d, output reg q);
  always @(posedge cp or negedge rn)
    if(!rn) q<=0; else q<=d;
endmodule

module jk76(input cp, pn, rn, j, k, output reg q);
  always @(negedge cp or negedge pn or negedge rn)
    if(!rn) q<=0; else if(!pn) q<=1; else q<=(j & ~q) | (~k & q);
endmodule

module decoder138(input [2:0] addr, input g1, g2an, g2bn, output [7:0] yn);
  assign yn=(g1 && !g2an && !g2bn)? ~(8'b1<<addr):8'hff;
endmodule

module rtl(input cp,rn,dir,output [2:0] r,s,output [7:0] yr,ys,output jd);
  d74 d0(cp,rn,~r[0],r[0]);
  d74 d1(~r[0],rn,~r[1],r[1]);
  d74 d2(~r[1],rn,~r[2],r[2]);
  jk76 j0(cp,1'b1,rn,1'b1,1'b1,jd);
  decoder138 u3(r,1'b1,1'b0,1'b0,yr);
  wire t1=s[0]^dir;
  wire t2=t1 & (s[1]^dir);
  d74 s0(cp,rn,~s[0],s[0]);
  d74 s1(cp,rn,s[1]^t1,s[1]);
  d74 s2(cp,rn,s[2]^t2,s[2]);
  decoder138 u6(s,1'b1,1'b0,1'b0,ys);
endmodule

// Test all eight initial-state and JK combinations independently.
module tb;
  reg test_cp,test_j,test_k,clr,pre;
  wire test_q;
  integer vector, failed;
  jk76 vectors(test_cp,pre,clr,test_j,test_k,test_q);
  initial begin
    failed=0;test_cp=1;pre=1;clr=1;
    for(vector=0;vector<8;vector=vector+1) begin
      #1 test_cp=1; clr=vector[2]; pre=~vector[2];
      #1 clr=1; pre=1; test_j=vector[1];test_k=vector[0];
      #1 test_cp=0;
      #1 if(test_q !== (vector[2]? ~vector[0] : vector[1])) failed=failed+1;
      $display("JK %03b => %b",vector[2:0],test_q);
    end
    $display("JK_VECTORS=8 ERRORS=%0d",failed);
  end
  reg cp,rn,pn,j,k,dir;
  wire [2:0] r,s; wire [7:0] yr,ys; wire jt,jd;
  integer fd,i,errors,n,expect_s;
  rtl top(cp,rn,dir,r,s,yr,ys,jd);
  jk76 test(cp,pn,rn,j,k,jt);
  initial begin cp=0; forever #10 cp=~cp;end
  initial begin
    rn=1;pn=1;dir=0;j=1;k=0;
    #1 rn=0; #4 rn=1;
    #20 j=0;k=1;
    #20 j=1;
    #20 j=0;k=0;
    #20 j=0;k=1; #20 pn=0; #3 pn=1; j=0;k=0;
    #53 dir=1;
    #160 dir=0;
  end
  initial begin
    fd=$fopen("trace.csv","w");
    $fdisplay(fd,"ns,cp,rn,pn,j,k,jt,jd,r,yr,dir,s,ys");
    errors=0;expect_s=0;
    for(i=0;i<=340;i=i+1) begin
      #0.5;
      $fdisplay(fd,"%0d,%b,%b,%b,%b,%b,%b,%b,%0d,%02h,%b,%0d,%02h",i,cp,rn,pn,j,k,jt,jd,r,yr,dir,s,ys);
      if(i>=2) begin
        n=(i+10)/20;
        if(i%20==10) expect_s=(expect_s+(dir?7:1))%8;
        if(r!==n%8 || s!==expect_s || yr!==~(8'b1<<r) || ys!==~(8'b1<<s) ||
           jd!==(i/20)%2 || jt!==((i>=20 && i<40) || (i>=60 && i<100) || i>=105)) begin
          $display("ERROR t=%0d",i); errors=errors+1;
        end
      end
      #0.5;
    end
    $fclose(fd);
    $display("SAMPLES=339 ERRORS=%0d",errors);
    $finish;
  end
endmodule
