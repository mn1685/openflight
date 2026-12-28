(* Independent reference cases for tests/test_outdoor.py *)
flight[s_,la_,rpm_,axis_,wind_,rho_,slope_]:=Module[{v0=s*.44704,a=la Degree,b=axis Degree,tr,u,sp,cd,cl,n,acc,p,v,t,stop},
n={0,-Cos[b],Sin[b]};
acc[vel_?VectorQ,time_?NumericQ]:=Module[{r=vel-wind,speed,par,cross},
speed=Norm[r];par=Min[.75,.02135 rpm Pi Exp[-.04 time]/(30 speed)];cross=Cross[n,r];
{0,0,-9.81}+rho Pi .02135^2 speed^2/(2 .04593) (-(.1304+.9287 par-.8259 par^2) Normalize[r]+If[par==0,0,.0504+1.2031 par-1.149 par^2] Normalize[cross])];
tr=NDSolveValue[{p'[t]==v[t],v'[t]==acc[v[t],t],p[0]=={0,0,0},v[0]==v0 {Cos[a],0,Sin[a]},WhenEvent[{-slope,0,1}.p[t]<0,"StopIntegration"]},p,{t,0,15},MaxStepSize->.01];
stop=tr["Domain"][[1,2]];{stop,tr[stop] 1.09361}];
Print[{60*125,170*134.38 Sin[22.33 Degree]^1.2,ArcTan[40,-2]/Degree//N,ArcTan[Sqrt[40^2+2^2],-3]/Degree//N,flight[134,18.2,7894,0,{0,0,0},1.225,0],flight[165,11,2700,10,{-3,4,0},1.15,.02],flight[125,15,0,0,{0,0,0},0,0]}];
s[v_,a_]:=170 v Sin[a Degree]^1.2;
plane[h_,l_,p_,a_]:=Module[{u=Cross[{Cos[a] Cos[p],Cos[a] Sin[p],Sin[a]},{Cos[l] Cos[h],Cos[l] Sin[h],Sin[l]}]},ArcTan[u.{Sin[h],-Cos[h],0},Last[u]]/Degree];
Print[N[{plane[2 Degree,18 Degree,-1 Degree,-4 Degree],Table[{d,s[130,d],D[s[130,x],x]/.x->d},{d,{5,10,20,30}}],s[134,18.2]}]];
