#include <libobsensor/ObSensor.hpp>
#include <iostream>
#include <fstream>
#include <filesystem>
#include <iomanip>
#include <thread>
#include <chrono>
#include <csignal>
volatile std::sig_atomic_t alive=1;
void stop(int){alive=0;}
int main(int argc,char**argv){try{
 if(argc!=3){std::cerr<<"Usage: gemini_stream OUTPUT_DIRECTORY CAMERA_SERIAL\n";return 2;}
 std::filesystem::path out(argv[1]);std::filesystem::create_directories(out);
 const std::string serial(argv[2]);
 std::signal(SIGTERM,stop);std::signal(SIGINT,stop);ob::Context::setLoggerSeverity(OB_LOG_SEVERITY_ERROR);
 ob::Context ctx;ctx.enableNetDeviceEnumeration(true);std::this_thread::sleep_for(std::chrono::seconds(3));auto devices=ctx.queryDeviceList();std::shared_ptr<ob::Device> dev;
 for(uint32_t i=0;i<devices->getCount();i++)if(serial==devices->getSerialNumber(i)){dev=devices->getDevice(i);break;}
 if(!dev)throw std::runtime_error("Gemini 435Le not found for the selected serial");
 auto profile=dev->getSensor(OB_SENSOR_COLOR)->getStreamProfileList()->getVideoStreamProfile(1280,800,OB_FORMAT_MJPG,10);
 auto k=profile->getIntrinsic();auto d=profile->getDistortion();ob::Pipeline pipe(dev);auto conf=std::make_shared<ob::Config>();conf->enableStream(profile);pipe.start(conf);unsigned long n=0;
 while(alive){auto fs=pipe.waitForFrameset(1000);if(!fs||!fs->getColorFrame())continue;auto c=fs->getColorFrame();n++;
 auto name="frame-"+std::to_string(n)+".jpg";std::ofstream f(out/name,std::ios::binary);f.write((const char*)c->getData(),c->getDataSize());f.close();
 std::ofstream m(out/"latest.tmp");m<<std::setprecision(17)<<"{\"frame_id\":"<<n<<",\"file\":\""<<name<<"\",\"host_monotonic_s\":"<<std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count()<<",\"camera_serial\":\""<<dev->getDeviceInfo()->getSerialNumber()<<"\",\"intrinsics\":{\"width\":"<<k.width<<",\"height\":"<<k.height<<",\"fx\":"<<k.fx<<",\"fy\":"<<k.fy<<",\"ppx\":"<<k.cx<<",\"ppy\":"<<k.cy<<",\"model\":\"brown_conrady\",\"distortion_model_enum\":"<<int(d.model)<<",\"coeffs\":["<<d.k1<<","<<d.k2<<","<<d.p1<<","<<d.p2<<","<<d.k3<<","<<d.k4<<","<<d.k5<<","<<d.k6<<"]}}";m.close();std::filesystem::rename(out/"latest.tmp",out/"latest.json");
 if(n>50)std::filesystem::remove(out/("frame-"+std::to_string(n-50)+".jpg"));
 }pipe.stop();return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<std::endl;return 1;}}
