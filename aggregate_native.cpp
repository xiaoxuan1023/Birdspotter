// Optional full-data aggregation helper. App/query code remains Python.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>
#include <filesystem>
#include <zlib.h>
#include <sqlite3.h>
using namespace std;
namespace fs=std::filesystem;
struct Row { uint64_t event; uint32_t bird,hotspot,date; };
struct Hot { string id,name,state; double lat,lon; };
struct Bird { string common,scientific; };
uint64_t number(string_view s) {
 if(s.empty()) throw runtime_error("Empty numeric identifier");
 uint64_t n=0; for(char c:s){if(c<'0'||c>'9'||n>100000000000000000ULL)throw runtime_error("Invalid numeric field"); n=n*10+c-'0';} return n;
}
uint64_t hash64(uint64_t x){x+=0x9e3779b97f4a7c15ULL;x=(x^(x>>30))*0xbf58476d1ce4e5b9ULL;x=(x^(x>>27))*0x94d049bb133111ebULL;return x^(x>>31);}
vector<string_view> split(string_view s){
 vector<string_view> a;
 auto add=[&](string_view v){
  if(!v.empty()&&v.front()=='"'){
   if(v.size()<2||v.back()!='"')throw runtime_error("Unterminated quoted TSV field");
   char* begin=const_cast<char*>(v.data())+1;char* out=begin;
   for(size_t i=1;i+1<v.size();i++){char c=v[i];if(c=='"'&&i+2<v.size()&&v[i+1]=='"')++i;*out++=c;}
   v=string_view(begin,out-begin);
  }
  a.push_back(v);
 };
 size_t p=0;for(;;){size_t q=s.find('\t',p);if(q==s.npos){add(s.substr(p));break;}add(s.substr(p,q-p));p=q+1;}return a;
}
void sql(sqlite3* db,const char* text){char* e=nullptr;if(sqlite3_exec(db,text,nullptr,nullptr,&e)!=SQLITE_OK){string s=e?e:"SQL error";sqlite3_free(e);throw runtime_error(s);}}
struct Statement {
 sqlite3_stmt* s; sqlite3* db;
 Statement(sqlite3* d,const char* text):db(d){if(sqlite3_prepare_v2(db,text,-1,&s,nullptr)!=SQLITE_OK)throw runtime_error(sqlite3_errmsg(db));}
 ~Statement(){sqlite3_finalize(s);}
 void integer(int i,uint64_t x){sqlite3_bind_int64(s,i,(sqlite3_int64)x);}
 void text(int i,const string& x){sqlite3_bind_text(s,i,x.c_str(),-1,SQLITE_TRANSIENT);}
 void real(int i,double x){sqlite3_bind_double(s,i,x);}
 void done(){if(sqlite3_step(s)!=SQLITE_DONE)throw runtime_error(sqlite3_errmsg(db));sqlite3_reset(s);sqlite3_clear_bindings(s);}
};
int main(int argc,char**argv){
 try{
  if(argc!=5 && argc!=6)throw runtime_error("usage: native INPUT STAGING_DB SHARD_DIR LIMIT(0=all) [knowledge]");
  bool knowledge=argc==6 && string(argv[5])=="knowledge";
  if(argc==6 && !knowledge)throw runtime_error("Unknown native mode");
  string source=argv[1],dbpath=argv[2],dir=argv[3]; uint64_t limit=number(argv[4]);
  if(fs::exists(dbpath)||fs::exists(dir))throw runtime_error("Output or shard directory exists");
  fs::create_directories(dir);
  const size_t N=64;
  vector<ofstream> shards(N); for(size_t i=0;i<N;i++){shards[i].open(dir+"/"+to_string(i)+".bin",ios::binary);if(!shards[i])throw runtime_error("Cannot create shard");}
  auto start=chrono::steady_clock::now();
  auto elapsed=[&](){return chrono::duration_cast<chrono::seconds>(chrono::steady_clock::now()-start).count();};
  gzFile input=gzopen(source.c_str(),"rb");if(!input)throw runtime_error("Cannot open gzip source");gzbuffer(input,1<<20);
  vector<char> buffer(1<<20);
  auto read=[&]()->bool{
   char* p=gzgets(input,buffer.data(),(int)buffer.size());
   if(!p){int e;const char* msg=gzerror(input,&e);if(e!=Z_OK&&e!=Z_STREAM_END)throw runtime_error(msg);return false;}
   size_t n=char_traits<char>::length(p);if(n==buffer.size()-1&&p[n-1]!='\n')throw runtime_error("Input line exceeds 1MiB");
   while(n&&(p[n-1]=='\n'||p[n-1]=='\r'))p[--n]=0;return true;
  };
  if(!read())throw runtime_error("Empty input");
  auto header=split(buffer.data()); map<string,size_t> col;for(size_t i=0;i<header.size();i++)col[string(header[i])]=i;
  vector<string> required={"COMMON NAME","SCIENTIFIC NAME","OBSERVATION COUNT","STATE CODE","LOCALITY","LOCALITY ID","LATITUDE","LONGITUDE","OBSERVATION DATE","SAMPLING EVENT IDENTIFIER","ALL SPECIES REPORTED","GROUP IDENTIFIER"};
  for(auto& s:required)if(!col.count(s))throw runtime_error("Missing column: "+s);
  // This helper deliberately accepts only the reduced TSV produced by filter_birds.awk.
  if(header.size()!=14)throw runtime_error("Native helper requires the reduced 14-column TSV");
  vector<size_t> ix;for(auto&s:required)ix.push_back(col[s]);
  unordered_map<string,uint32_t> birdids,hotids;vector<Bird> birds;vector<Hot> hots;
  uint64_t total=0,complete=0,incomplete=0,outscope=0;
  while((!limit||total<limit)&&read()){
   ++total;auto fields=split(buffer.data());
   if(fields.size()<13||fields.size()>14)throw runtime_error("Wrong field count at row "+to_string(total));
   while(fields.size()<14)fields.push_back("");
   auto get=[&](size_t i){return fields[ix[i]];};
   auto date=get(8);if(date.size()!=10||date[4]!='-'||date[7]!='-')throw runtime_error("Invalid date");
   int y=(int)number(date.substr(0,4)),m=(int)number(date.substr(5,2)),d=(int)number(date.substr(8,2));
   int days[]={0,31,28,31,30,31,30,31,31,30,31,30,31};if(y%4==0&&(y%100!=0||y%400==0))days[2]=29;
   if(m<1||m>12||d<1||d>days[m])throw runtime_error("Invalid calendar date");
   if(y<2023||y>2025||get(3).substr(0,3)!="US-"){++outscope;continue;}
   if(get(10)=="0"){++incomplete;continue;}if(get(10)!="1")throw runtime_error("Invalid complete flag");
   if(get(2)!="X"&&number(get(2))<1)throw runtime_error("Non-positive count");
   for(int i:{0,1,4,5,9})if(get(i).empty())throw runtime_error("Missing required value");
   auto sci=string(get(1));auto bi=birdids.find(sci);uint32_t bid;
   if(bi==birdids.end()){bid=(uint32_t)birds.size()+1;birds.push_back({string(get(0)),sci});birdids.emplace(sci,bid);}else bid=bi->second;
   string local(get(5));auto hi=hotids.find(local);uint32_t hid;
   if(hi==hotids.end()){
    hid=(uint32_t)hots.size()+1;if(hid>=(1U<<28))throw runtime_error("Too many hotspots");
    double lat=stod(string(get(6))),lon=stod(string(get(7)));if(!(lat>=-90&&lat<=90&&lon>=-180&&lon<=180))throw runtime_error("Invalid coordinates");
    hots.push_back({local,string(get(4)),string(get(3)),lat,lon});hotids.emplace(local,hid);
   }else hid=hi->second;
   auto group=get(11),event=get(9);bool shared=!group.empty();auto key=shared?group:event;
   if(key.front()!=(shared?'G':'S'))throw runtime_error("Unexpected checklist identifier");
   uint64_t eid=number(key.substr(1));if(eid>=(1ULL<<63))throw runtime_error("Checklist identifier overflow");if(shared)eid|=1ULL<<63;
   Row row{eid,bid,hid,(uint32_t)(y*10000+m*100+d)};
   auto bucket=hash64(eid^(uint64_t(hid)<<32))%N;shards[bucket].write((char*)&row,sizeof(row));
   if(!shards[bucket])throw runtime_error("Shard write failed: check free disk");
   ++complete;
   if(total%1000000==0)cout<<"{\"phase\":\"partition\",\"rows_read\":"<<total<<",\"complete_rows\":"<<complete<<",\"elapsed_seconds\":"<<elapsed()<<"}"<<endl;
  }
  int code=gzclose(input);if(code!=Z_OK)throw runtime_error("gzip close/integrity error");for(auto& f:shards){f.close();if(f.fail())throw runtime_error("Shard flush failed");}
  // Knowledge mode reuses exact checklist deduplication, without retaining hotspot aggregates.
  size_t B=birds.size()+1;
  if(knowledge && B>5001)throw runtime_error("Knowledge species matrix guard exceeded");
  map<string,size_t> stateids;
  for(auto& h:hots)stateids.emplace(h.state,0);
  size_t st=0;for(auto& item:stateids)item.second=st++;
  size_t F=stateids.size()*12;
  vector<size_t> hotstate(hots.size()+1);
  for(size_t j=0;j<hots.size();j++)hotstate[j+1]=stateids.at(hots[j].state);
  vector<vector<uint64_t>> pairs(knowledge?2:0,vector<uint64_t>(knowledge?B*B:0,0));
  vector<vector<uint64_t>> margins(knowledge?3:0,vector<uint64_t>(B,0));
  vector<vector<uint64_t>> regionEffort(knowledge?3:0,vector<uint64_t>(F,0));
  vector<vector<uint64_t>> profileCounts(knowledge?3:0,vector<uint64_t>(knowledge?B*F:0,0));
  struct Eval {string state,token,birds;uint32_t month;};
  vector<Eval> evaluation;
  uint64_t temporalConflicts=0;uint64_t splitEvents[3]={0,0,0};
  unordered_map<uint64_t,uint64_t> effort,sightings;
  uint64_t eventcount=0,detectioncount=0,conflicts=0;
  auto increment=[&](auto& values,uint64_t key){++values[key];if(values.size()>50000000)throw runtime_error("Aggregate memory guard exceeded (50m keys)");};
  for(size_t shard=0;shard<N;shard++){
   string path=dir+"/"+to_string(shard)+".bin";auto bytes=fs::file_size(path);
   if(bytes%sizeof(Row)||bytes>512ULL*1024*1024)throw runtime_error("Shard corrupt or above 512MiB memory guard");
   vector<Row> rows(bytes/sizeof(Row));ifstream f(path,ios::binary);if(bytes&&!f.read((char*)rows.data(),bytes))throw runtime_error("Shard read failed");f.close();
   sort(rows.begin(),rows.end(),[](auto&a,auto&b){if(a.event!=b.event)return a.event<b.event;if(a.hotspot!=b.hotspot)return a.hotspot<b.hotspot;if(a.bird!=b.bird)return a.bird<b.bird;return a.date<b.date;});
   size_t i=0;
   while(i<rows.size()){
    size_t end=i;uint32_t first=rows[i].date,last=first,hid=rows[i].hotspot;
    while(end<rows.size()&&rows[end].event==rows[i].event&&rows[end].hotspot==hid){first=min(first,rows[end].date);last=max(last,rows[end].date);++end;}
    if(first!=last)++conflicts;++eventcount;uint32_t month=(first/100)%100;
    if(!knowledge){increment(effort,(uint64_t(hid)<<4)|month);increment(effort,uint64_t(hid)<<4);}
    uint32_t previous=0;vector<uint32_t> unique;
    for(size_t j=i;j<end;j++)if(rows[j].bird!=previous){
     previous=rows[j].bird;++detectioncount;
     if(knowledge)unique.push_back(previous);
     else {uint64_t key=(uint64_t(previous)<<32)|(uint64_t(hid)<<4);increment(sightings,key|month);increment(sightings,key);}
    }
    if(knowledge){
     int phase=(first/10000<2025)?1:2;
     if((first/10000<2025)!=(last/10000<2025)){phase=-1;++temporalConflicts;}
     size_t feature=hotstate[hid]*12+month-1;
     ++splitEvents[0];++regionEffort[0][feature];
     if(phase>0){++splitEvents[phase];++regionEffort[phase][feature];}
     for(auto bid:unique){++margins[0][bid];++profileCounts[0][bid*F+feature];if(phase>0){++margins[phase][bid];++profileCounts[phase][bid*F+feature];}}
     for(size_t a=0;a<unique.size();a++)for(size_t b=a+1;b<unique.size();b++){
      size_t pos=unique[a]*B+unique[b];++pairs[0][pos];if(phase==1)++pairs[1][pos];
     }
     uint64_t token=hash64(rows[i].event^(uint64_t(hid)<<32));
     if(phase==2 && unique.size()>=4 && token%512==0 && evaluation.size()<10000){
      string ids="[";for(size_t a=0;a<unique.size();a++){if(a)ids+=",";ids+=to_string(unique[a]);}ids+="]";
      evaluation.push_back({hots[hid-1].state,to_string(token),ids,month});
     }
    }
    i=end;
   }
   fs::remove(path);
   cout<<"{\"phase\":\"deduplicate\",\"shards_done\":"<<shard+1<<",\"shards_total\":"<<N<<",\"unique_checklists\":"<<eventcount<<",\"aggregate_keys\":"<<sightings.size()<<",\"elapsed_seconds\":"<<elapsed()<<"}"<<endl;
  }
  fs::remove(dir);
  sqlite3* db=nullptr;if(sqlite3_open(dbpath.c_str(),&db)!=SQLITE_OK)throw runtime_error("Cannot create SQLite output");
  if(knowledge){
   sql(db,"PRAGMA journal_mode=DELETE; PRAGMA synchronous=NORMAL; BEGIN; CREATE TABLE birds(id INTEGER PRIMARY KEY,common TEXT NOT NULL,scientific TEXT NOT NULL UNIQUE); CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL); CREATE TABLE marginals(split TEXT,bird INTEGER,checklists INTEGER,PRIMARY KEY(split,bird)) WITHOUT ROWID; CREATE TABLE edges(split TEXT,a INTEGER,b INTEGER,shared INTEGER,weight REAL,PRIMARY KEY(split,a,b)) WITHOUT ROWID; CREATE TABLE bins(split TEXT,id INTEGER,state TEXT,month INTEGER,checklists INTEGER,PRIMARY KEY(split,id)) WITHOUT ROWID; CREATE TABLE profiles(split TEXT,bird INTEGER,bin INTEGER,seen INTEGER,frequency REAL,value REAL,PRIMARY KEY(split,bird,bin)) WITHOUT ROWID; CREATE TABLE evaluation_cases(id INTEGER PRIMARY KEY,state TEXT,month INTEGER,token TEXT,birds TEXT);");
   {Statement q(db,"INSERT INTO birds VALUES(?,?,?)");for(size_t a=0;a<birds.size();a++){q.integer(1,a+1);q.text(2,birds[a].common);q.text(3,birds[a].scientific);q.done();}}
   string labels[3]={"full","train","test"};
   {Statement q(db,"INSERT INTO marginals VALUES(?,?,?)");for(int phase=0;phase<3;phase++)for(size_t a=1;a<B;a++)if(margins[phase][a]){q.text(1,labels[phase]);q.integer(2,a);q.integer(3,margins[phase][a]);q.done();}}
   uint64_t edgecount=0;
   {Statement q(db,"INSERT INTO edges VALUES(?,?,?,?,?)");for(int phase=0;phase<2;phase++)for(size_t a=1;a<B;a++)for(size_t b=a+1;b<B;b++){uint64_t n=pairs[phase][a*B+b];if(!n)continue;q.text(1,labels[phase]);q.integer(2,a);q.integer(3,b);q.integer(4,n);q.real(5,double(n)/double(margins[phase][a]+margins[phase][b]-n));q.done();if(!phase)++edgecount;}}
   {Statement q(db,"INSERT INTO bins VALUES(?,?,?,?,?)");for(int phase=0;phase<3;phase++)for(auto&[state,idx]:stateids)for(size_t m=0;m<12;m++){size_t f=idx*12+m;if(!regionEffort[phase][f])continue;q.text(1,labels[phase]);q.integer(2,f+1);q.text(3,state);q.integer(4,m+1);q.integer(5,regionEffort[phase][f]);q.done();}}
   {Statement q(db,"INSERT INTO profiles VALUES(?,?,?,?,?,?)");for(int phase=0;phase<3;phase++)for(size_t a=1;a<B;a++){
    double squares=0;for(size_t f=0;f<F;f++)if(profileCounts[phase][a*F+f]){double v=double(profileCounts[phase][a*F+f])/regionEffort[phase][f];squares+=v*v;}
    if(squares==0)continue;double norm=sqrt(squares);
    for(size_t f=0;f<F;f++)if(profileCounts[phase][a*F+f]){uint64_t n=profileCounts[phase][a*F+f];double frequency=double(n)/regionEffort[phase][f];q.text(1,labels[phase]);q.integer(2,a);q.integer(3,f+1);q.integer(4,n);q.real(5,frequency);q.real(6,frequency/norm);q.done();}
   }}
   {Statement q(db,"INSERT INTO evaluation_cases(state,month,token,birds) VALUES(?,?,?,?)");for(auto& e:evaluation){q.text(1,e.state);q.integer(2,e.month);q.text(3,e.token);q.text(4,e.birds);q.done();}}
   sql(db,"COMMIT; CREATE INDEX edges_b ON edges(split,b); CREATE INDEX profiles_bin ON profiles(split,bin,bird); ANALYZE;");sqlite3_close(db);
   ofstream stats(dbpath+".stats.json");stats<<"{\"rows_read\":"<<total<<",\"complete_rows\":"<<complete<<",\"incomplete_rows\":"<<incomplete<<",\"out_of_scope\":"<<outscope<<",\"species\":"<<birds.size()<<",\"hotspots\":"<<hots.size()<<",\"unique_complete_checklists\":"<<eventcount<<",\"unique_detections\":"<<detectioncount<<",\"date_conflict_groups\":"<<conflicts<<",\"temporal_boundary_conflicts\":"<<temporalConflicts<<",\"train_checklists\":"<<splitEvents[1]<<",\"test_checklists\":"<<splitEvents[2]<<",\"graph_edges\":"<<edgecount<<",\"profile_dimensions\":"<<F<<",\"evaluation_cases\":"<<evaluation.size()<<",\"elapsed_seconds\":"<<elapsed()<<"}"<<endl;
   cout<<"Knowledge aggregation complete in "<<elapsed()<<" seconds."<<endl;return 0;
  }
  sql(db,"PRAGMA journal_mode=DELETE; PRAGMA synchronous=NORMAL; PRAGMA cache_size=-65536; BEGIN; CREATE TABLE birds(id INTEGER PRIMARY KEY,common TEXT NOT NULL,scientific TEXT NOT NULL UNIQUE); CREATE TABLE hotspots(id INTEGER PRIMARY KEY,locality_id TEXT UNIQUE NOT NULL,name TEXT NOT NULL,state TEXT NOT NULL,latitude REAL,longitude REAL); CREATE TABLE effort(hotspot INTEGER,month INTEGER,checklists INTEGER); CREATE TABLE sightings(bird INTEGER,hotspot INTEGER,month INTEGER,seen INTEGER); CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);");
  {Statement s(db,"INSERT INTO birds VALUES(?,?,?)");for(size_t i=0;i<birds.size();i++){s.integer(1,i+1);s.text(2,birds[i].common);s.text(3,birds[i].scientific);s.done();}}
  {Statement s(db,"INSERT INTO hotspots VALUES(?,?,?,?,?,?)");for(size_t i=0;i<hots.size();i++){auto&h=hots[i];s.integer(1,i+1);s.text(2,h.id);s.text(3,h.name);s.text(4,h.state);s.real(5,h.lat);s.real(6,h.lon);s.done();}}
  {Statement s(db,"INSERT INTO effort VALUES(?,?,?)");for(auto&[key,n]:effort){s.integer(1,key>>4);s.integer(2,key&15);s.integer(3,n);s.done();}}
  {vector<uint64_t> ordered;ordered.reserve(sightings.size());for(auto& item:sightings)ordered.push_back(item.first);sort(ordered.begin(),ordered.end());
   Statement s(db,"INSERT INTO sightings VALUES(?,?,?,?)");for(uint64_t key:ordered){auto n=sightings.at(key);s.integer(1,key>>32);s.integer(2,(key&0xFFFFFFFFULL)>>4);s.integer(3,key&15);s.integer(4,n);s.done();}}
  sightings.clear();sightings.rehash(0);effort.clear();effort.rehash(0);
  cout<<"Aggregate tables written; building SQLite query indexes..."<<endl;
  sql(db,"COMMIT; CREATE UNIQUE INDEX effort_lookup ON effort(hotspot,month); CREATE UNIQUE INDEX sightings_lookup ON sightings(bird,month,hotspot); CREATE INDEX birds_common ON birds(common COLLATE NOCASE); ANALYZE;");sqlite3_close(db);
  ofstream stats(dbpath+".stats.json");stats<<"{\"rows_read\":"<<total<<",\"complete_rows\":"<<complete<<",\"incomplete_rows\":"<<incomplete<<",\"out_of_scope\":"<<outscope<<",\"species\":"<<birds.size()<<",\"hotspots\":"<<hots.size()<<",\"unique_complete_checklists\":"<<eventcount<<",\"unique_detections\":"<<detectioncount<<",\"date_conflict_groups\":"<<conflicts<<",\"elapsed_seconds\":"<<elapsed()<<"}"<<endl;
  cout<<"Native aggregation finished in "<<elapsed()<<" seconds."<<endl;
 }catch(const exception&e){cerr<<"Error: "<<e.what()<<endl;return 1;}
}
