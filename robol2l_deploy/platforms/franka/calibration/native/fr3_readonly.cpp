#include <franka/robot.h>
#include <array>
#include <iostream>
#include <iomanip>
#include <string>
template<size_t N> void array_json(const std::array<double,N>& a) {
  std::cout << '[';
  for(size_t i=0;i<N;i++) {if(i) std::cout << ','; std::cout << a[i];}
  std::cout << ']';
}
void matrix_json(const std::array<double,16>& a) {
  std::cout << '[';
  for(size_t r=0;r<4;r++) {if(r) std::cout << ','; std::cout << '[';
    for(size_t c=0;c<4;c++) {if(c) std::cout << ','; std::cout << a[c*4+r];}
    std::cout << ']';}
  std::cout << ']';
}
int main(int argc,char**argv){try{if(argc!=3 || std::string(argv[2])!="state")throw std::runtime_error("Read-only: IP state only");franka::Robot robot(argv[1],franka::RealtimeConfig::kIgnore);auto s=robot.readOnce();std::cout<<std::setprecision(17)<<"{\"q\":";array_json(s.q);std::cout<<",\"dq\":";array_json(s.dq);std::cout<<",\"T_base_ee\":";matrix_json(s.O_T_EE);std::cout<<",\"F_T_EE\":";matrix_json(s.F_T_EE);std::cout<<",\"has_errors\":"<<(s.current_errors?"true":"false")<<"}\n";}catch(const std::exception&e){std::cerr<<e.what();return 1;}}
