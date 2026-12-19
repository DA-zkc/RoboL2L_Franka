// Read-only timestamped state snapshots. No control or recovery API calls.
#include <franka/robot.h>
#include <array>
#include <chrono>
#include <iostream>
#include <iomanip>
#include <string>
double mono(){return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();}
double wall(){return std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();}
template<size_t N> void array_json(const std::array<double,N>& a){std::cout<<'[';for(size_t i=0;i<N;i++){if(i)std::cout<<',';std::cout<<a[i];}std::cout<<']';}
void matrix_json(const std::array<double,16>& a){std::cout<<'[';for(size_t r=0;r<4;r++){if(r)std::cout<<',';std::cout<<'[';for(size_t c=0;c<4;c++){if(c)std::cout<<',';std::cout<<a[c*4+r];}std::cout<<']';}std::cout<<']';}
void emit(const franka::RobotState&s,double m0,double w0,double m1,double w1,const char*basis){
 std::cout<<std::setprecision(17)<<"{\"host_event_begin_monotonic_s\":"<<m0<<",\"host_event_end_monotonic_s\":"<<m1<<",\"host_event_begin_realtime_s\":"<<w0<<",\"host_event_end_realtime_s\":"<<w1<<",\"timestamp_basis\":\""<<basis<<"\",\"robot_time_ms\":"<<s.time.toMSec()<<",\"robot_mode\":"<<int(s.robot_mode)<<",\"q\":";array_json(s.q);std::cout<<",\"dq\":";array_json(s.dq);std::cout<<",\"T_base_ee\":";matrix_json(s.O_T_EE);std::cout<<",\"F_T_EE\":";matrix_json(s.F_T_EE);std::cout<<",\"has_errors\":"<<(s.current_errors?"true":"false")<<"}\n"<<std::flush;
}
int main(int argc,char**argv){try{
 if(argc<3)throw std::runtime_error("Read-only: IP state | state-stream SECONDS");
 std::string action=argv[2];bool stream=action=="state-stream";
 if((action=="state" && argc!=3)||(stream && argc!=4)||(action!="state"&&!stream))throw std::runtime_error("Only read-only state actions supported");
 double duration=stream?std::stod(argv[3]):0;if(stream&&!(duration>=1&&duration<=30))throw std::runtime_error("Duration must be 1..30 seconds");
 franka::Robot robot(argv[1],franka::RealtimeConfig::kIgnore);
 if(!stream){auto m0=mono(),w0=wall();auto s=robot.readOnce();auto w1=wall(),m1=mono();emit(s,m0,w0,m1,w1,"readOnce_request_return");}
 else{auto start=mono();double last=0;robot.read([&](const franka::RobotState&s){auto m=mono(),w=wall();if(m-last>=.02){emit(s,m,w,m,w,"read_callback_receipt");last=m;}return m-start<duration;});}
 return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<std::endl;return 1;}}
