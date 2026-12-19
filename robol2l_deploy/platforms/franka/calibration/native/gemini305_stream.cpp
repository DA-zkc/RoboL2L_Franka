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
 if(argc!=3){std::cerr<<"Usage: gemini305_stream OUTPUT_DIRECTORY CAMERA_SERIAL\n";return 2;}
 std::filesystem::path out(argv[1]);std::filesystem::create_directories(out);
 const std::string serial(argv[2]);
 std::signal(SIGTERM,stop);std::signal(SIGINT,stop);ob::Context::setLoggerSeverity(OB_LOG_SEVERITY_ERROR);
 ob::Context ctx;
 ctx.setUvcBackendType(OB_UVC_BACKEND_TYPE_V4L2);
 ctx.setTimestampClockType(OB_CLOCK_TYPE_REALTIME);
 ctx.enableNetDeviceEnumeration(false);
 std::this_thread::sleep_for(std::chrono::seconds(3));
 auto devices=ctx.queryDeviceList();
 std::shared_ptr<ob::Device> dev;
 for(uint32_t i=0;i<devices->getCount();i++){
  if(std::string(devices->getName(i)).find("305")==std::string::npos)continue;
  // V4L2 enumeration may omit the serial. Query the opened device.
  auto candidate=devices->getDevice(i);
  if(serial==candidate->getDeviceInfo()->getSerialNumber()){dev=candidate;break;}
 }
 if(!dev)throw std::runtime_error("USB Gemini 305 not found for the selected serial");
 const bool global_supported=dev->isGlobalTimestampSupported();
 if(!global_supported)throw std::runtime_error("Gemini 305 global capture timestamps are unavailable");
 dev->enableGlobalTimestamp(true);
 std::string stream_id=std::to_string(std::chrono::steady_clock::now().time_since_epoch().count());
 auto profile=dev->getSensor(OB_SENSOR_COLOR)->getStreamProfileList()->getVideoStreamProfile(1280,800,OB_FORMAT_MJPG,10);
 std::cerr<<dev->getDeviceInfo()->getName()<<" serial="<<dev->getDeviceInfo()->getSerialNumber()<<std::endl;
 auto k=profile->getIntrinsic();auto d=profile->getDistortion();ob::Pipeline pipe(dev);auto conf=std::make_shared<ob::Config>();conf->enableStream(profile);pipe.start(conf);unsigned long n=0;
 while(alive){auto request=std::chrono::steady_clock::now();auto fs=pipe.waitForFrameset(1000);if(!fs||!fs->getColorFrame())continue;auto dequeue_mono=std::chrono::steady_clock::now();auto dequeue_wall=std::chrono::system_clock::now();auto c=fs->getColorFrame();n++;
 auto name="frame-"+stream_id+"-"+std::to_string(n)+".jpg";std::ofstream f(out/name,std::ios::binary);f.write((const char*)c->getData(),c->getDataSize());f.close();
 std::ofstream m(out/"latest.tmp");m<<std::setprecision(17)<<"{\"frame_id\":"<<n<<",\"file\":\""<<name<<"\",\"host_monotonic_s\":"<<std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count()<<",\"request_monotonic_s\":"<<std::chrono::duration<double>(request.time_since_epoch()).count()<<",\"camera_serial\":\""<<dev->getDeviceInfo()->getSerialNumber()<<"\",\"stream_instance_id\":\""<<stream_id<<"\",\"sdk_frame_index\":"<<c->getIndex()<<",\"device_timestamp_us\":"<<c->getTimeStampUs()<<",\"sdk_receive_realtime_us\":"<<c->getSystemTimeStampUs()<<",\"global_capture_realtime_us\":"<<(global_supported?c->getGlobalTimeStampUs():0)<<",\"global_timestamp_supported\":"<<(global_supported?"true":"false")<<",\"sdk_host_clock\":\"realtime\",\"host_dequeue_monotonic_s\":"<<std::chrono::duration<double>(dequeue_mono.time_since_epoch()).count()<<",\"host_dequeue_realtime_s\":"<<std::chrono::duration<double>(dequeue_wall.time_since_epoch()).count()<<",\"intrinsics\":{\"width\":"<<k.width<<",\"height\":"<<k.height<<",\"fx\":"<<k.fx<<",\"fy\":"<<k.fy<<",\"ppx\":"<<k.cx<<",\"ppy\":"<<k.cy<<",\"model\":\"brown_conrady\",\"distortion_model_enum\":"<<int(d.model)<<",\"coeffs\":["<<d.k1<<","<<d.k2<<","<<d.p1<<","<<d.p2<<","<<d.k3<<","<<d.k4<<","<<d.k5<<","<<d.k6<<"]}}";m.close();std::filesystem::copy_file(out/"latest.tmp",out/(name+".json"),std::filesystem::copy_options::overwrite_existing);std::filesystem::rename(out/"latest.tmp",out/"latest.json");
 if(n>50){auto old="frame-"+stream_id+"-"+std::to_string(n-50)+".jpg";std::filesystem::remove(out/old);std::filesystem::remove(out/(old+".json"));}
 }pipe.stop();return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<std::endl;return 1;}}
