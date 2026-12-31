// Measures how a storage engine's reads recover after a write-heavy phase.
//
//   just    load -> updates ---------------> empty cache -> reads
//   rested  load -> updates -> leave idle -> empty cache -> reads
//   fresh   load the same final data ------> empty cache -> reads
//   cleanup as "just", and a full compaction starts together with the reads
//   switch  as "just", but universal is reopened as leveled before the reads
//
// Every read phase starts with an empty cache. Every value read is checked.

#include <rocksdb/advanced_cache.h>
#include <rocksdb/cache.h>
#include <rocksdb/db.h>
#include <rocksdb/filter_policy.h>
#include <rocksdb/listener.h>
#include <rocksdb/options.h>
#include <rocksdb/rate_limiter.h>
#include <rocksdb/statistics.h>
#include <rocksdb/table.h>
#include <rocksdb/version.h>
#include <wiredtiger.h>
#ifdef HAVE_ARCE  // built against ArceKV's fork of RocksDB (see setup_arce.sh)
#include <rocksdb/arce_dynamic_compaction.h>
#endif

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cinttypes>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#ifdef __APPLE__
#include <libproc.h>
#include <unistd.h>
#endif

namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

[[noreturn]] static void Die(const std::string& m) {
  std::cerr << "FATAL: " << m << std::endl;
  std::_Exit(1);
}

static double Secs(Clock::time_point a, Clock::time_point b) {
  return std::chrono::duration<double>(b - a).count();
}

// ---------------------------------------------------------------- settings

struct Config {
  std::string engine = "rocksdb-leveled";
  std::string state = "just";
  std::string db = "";
  std::string out = "";
  uint64_t records = 100000;
  uint64_t updates = 200000;
  uint64_t value_size = 1000;
  uint64_t threads = 4;
  uint64_t cache_mb = 64;
  uint64_t memtable_mb = 64;
  uint64_t bg_jobs = 4;
  uint64_t bg_mbps = 0;      // RocksDB flush+compaction limit, 0 = none
  uint64_t write_rate = 0;   // updates/s over all threads, 0 = no limit
  uint64_t read_secs = 30;
  uint64_t scan_pct = 10;
  uint64_t scan_len = 50;
  uint64_t rest_min = 60;    // rested: least idle time
  uint64_t rest_max = 1800;  // rested: give up waiting after this
  uint64_t direct = 1;       // bypass the operating system's cache
  uint64_t seed = 1;
  double zipf = 0;           // 0 = uniform
  double rt_threshold = 0.01;
  uint64_t rt_wakeup = 10;
  uint64_t full_verify = 1;
  uint64_t hint_delay = 120;  // arce-late: seconds before it is told of reads
};

static Config cfg;

static void ParseArgs(int argc, char** argv) {
  std::map<std::string, std::string*> strs = {{"engine", &cfg.engine},
      {"state", &cfg.state}, {"db", &cfg.db}, {"out", &cfg.out}};
  std::map<std::string, uint64_t*> ints = {{"records", &cfg.records},
      {"updates", &cfg.updates}, {"value_size", &cfg.value_size},
      {"threads", &cfg.threads}, {"cache_mb", &cfg.cache_mb},
      {"memtable_mb", &cfg.memtable_mb}, {"bg_jobs", &cfg.bg_jobs},
      {"bg_mbps", &cfg.bg_mbps}, {"write_rate", &cfg.write_rate},
      {"read_secs", &cfg.read_secs}, {"scan_pct", &cfg.scan_pct},
      {"scan_len", &cfg.scan_len}, {"rest_min", &cfg.rest_min},
      {"rest_max", &cfg.rest_max}, {"direct", &cfg.direct},
      {"seed", &cfg.seed}, {"rt_wakeup", &cfg.rt_wakeup},
      {"full_verify", &cfg.full_verify}, {"hint_delay", &cfg.hint_delay}};
  std::map<std::string, double*> dbls = {{"zipf", &cfg.zipf},
      {"rt_threshold", &cfg.rt_threshold}};
  for (int i = 1; i < argc; i++) {
    std::string a = argv[i];
    auto eq = a.find('=');
    if (a.rfind("--", 0) != 0 || eq == std::string::npos)
      Die("use --name=value, got " + a);
    std::string k = a.substr(2, eq - 2), v = a.substr(eq + 1);
    try {
      if (strs.count(k)) *strs[k] = v;
      else if (ints.count(k)) {
        if (v.empty() || v.find_first_not_of("0123456789") != std::string::npos)
          Die("bad value for --" + k + ": " + v);
        *ints[k] = std::stoull(v);
      } else if (dbls.count(k)) {
        size_t used = 0;
        *dbls[k] = std::stod(v, &used);
        if (used != v.size()) Die("bad value for --" + k + ": " + v);
      }
      else Die("unknown option --" + k);
    } catch (const std::exception&) { Die("bad value for --" + k); }
  }
  if (cfg.db.empty() || cfg.out.empty()) Die("--db and --out are required");
  if (cfg.state != "just" && cfg.state != "rested" && cfg.state != "fresh" &&
      cfg.state != "cleanup" && cfg.state != "switch")
    Die("--state must be just, rested, fresh, cleanup or switch");
  if (cfg.threads == 0 || cfg.records < cfg.threads || cfg.value_size < 16 ||
      cfg.scan_pct > 100 || cfg.scan_len == 0 || cfg.zipf < 0 || cfg.zipf >= 1)
    Die("bad settings");
}

// ---------------------------------------------------- keys, values, choices

static uint64_t Mix(uint64_t x) {  // splitmix64
  x += 0x9e3779b97f4a7c15ULL;
  x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
  x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
  return x ^ (x >> 31);
}

struct Rng {
  uint64_t s;
  explicit Rng(uint64_t seed) : s(Mix(seed)) {}
  uint64_t Next() { s += 0x9e3779b97f4a7c15ULL; return Mix(s); }
  double Unit() { return (Next() >> 11) * (1.0 / 9007199254740992.0); }
};

static double g_zetan = 0;  // computed once when zipf > 0

struct KeyPicker {
  Rng rng;
  explicit KeyPicker(uint64_t seed) : rng(seed) {}
  uint64_t Next() {
    const uint64_t n = cfg.records;
    if (cfg.zipf == 0) return rng.Next() % n;
    // Same method as YCSB; popular keys are then spread over the key space.
    const double th = cfg.zipf, u = rng.Unit(), uz = u * g_zetan;
    uint64_t rank;
    if (uz < 1.0) rank = 0;
    else if (uz < 1.0 + std::pow(0.5, th)) rank = 1;
    else {
      const double z2 = 1.0 + std::pow(0.5, th);
      const double eta =
          (1 - std::pow(2.0 / n, 1 - th)) / (1 - z2 / g_zetan);
      rank = (uint64_t)(n * std::pow(eta * u - eta + 1, 1.0 / (1 - th)));
    }
    return Mix(std::min(rank, n - 1)) % n;
  }
};

constexpr size_t kKeyLen = 16;
static void MakeKey(uint64_t id, char* buf) {
  buf[0] = 'k';
  for (int i = 15; i >= 1; i--) { buf[i] = '0' + id % 10; id /= 10; }
}

static std::vector<char> g_noise;
static void InitNoise() {
  g_noise.resize((1 << 20) + cfg.value_size + 8);
  Rng r(42);
  for (size_t i = 0; i + 8 <= g_noise.size(); i += 8) {
    uint64_t v = r.Next();
    memcpy(&g_noise[i], &v, 8);
  }
}
// Value = record id, version, then hard-to-compress filler.
static void MakeValue(uint64_t id, uint64_t ver, char* buf) {
  memcpy(buf, &id, 8);
  memcpy(buf + 8, &ver, 8);
  memcpy(buf + 16, &g_noise[Mix(id * 31 + ver) & ((1 << 20) - 1)],
         cfg.value_size - 16);
}

static std::vector<uint32_t> g_version;  // expected final version per record

static void CheckRecord(uint64_t id, const char* k, size_t kn, const char* v,
                        size_t vn) {
  char want[kKeyLen];
  MakeKey(id, want);
  if (kn != kKeyLen || memcmp(k, want, kKeyLen)) Die("wrong key returned");
  uint64_t gid, gver;
  if (vn != cfg.value_size) Die("wrong value size");
  memcpy(&gid, v, 8);
  memcpy(&gver, v + 8, 8);
  if (gid != id || gver != g_version[id])
    Die("wrong value for record " + std::to_string(id) + ": version " +
        std::to_string(gver) + ", expected " + std::to_string(g_version[id]));
}

// Each thread updates only its own records, so the final data is the same on
// every run and for every engine, whatever the thread timing.
struct UpdateStream {
  KeyPicker pick;
  uint64_t t;
  explicit UpdateStream(uint64_t thread)
      : pick(cfg.seed * 1000003 + thread), t(thread) {}
  uint64_t Next() {
    uint64_t k = pick.Next();
    k = k - k % cfg.threads + t;
    return k >= cfg.records ? k - cfg.threads : k;
  }
};
static uint64_t UpdatesFor(uint64_t t) {
  return cfg.updates / cfg.threads + (t < cfg.updates % cfg.threads ? 1 : 0);
}

// -------------------------------------------------------------- histograms

struct Hist {  // about 1.6% resolution, nanoseconds
  static constexpr int kSub = 64, kN = 64 * 40;
  std::vector<uint32_t> b = std::vector<uint32_t>(kN);
  uint64_t n = 0, sum = 0, max = 0;
  static int Index(uint64_t v) {
    if (v < kSub) return (int)v;
    int e = 63 - __builtin_clzll(v);
    return std::min(kN - 1, (e - 5) * kSub + (int)((v >> (e - 6)) - kSub));
  }
  static double Value(int i) {
    if (i < kSub) return i;
    int e = i / kSub + 5;
    return std::ldexp(kSub + i % kSub + 0.5, e - 6);
  }
  void Add(uint64_t v) { b[Index(v)]++; n++; sum += v; max = std::max(max, v); }
  void Merge(const Hist& o) {
    if (!o.n) return;
    for (int i = 0; i < kN; i++) b[i] += o.b[i];
    n += o.n; sum += o.sum; max = std::max(max, o.max);
  }
  void Clear() {
    if (n) std::fill(b.begin(), b.end(), 0);
    n = sum = max = 0;
  }
  double PctUs(double p) const {
    if (!n) return 0;
    uint64_t need = std::max<uint64_t>(1, (uint64_t)std::ceil(p * n)), c = 0;
    for (int i = 0; i < kN; i++)
      if ((c += b[i]) >= need) return std::min(Value(i), (double)max) / 1000;
    return max / 1000.0;
  }
  double MeanUs() const { return n ? sum / 1000.0 / n : 0; }
};

enum Op { kGet, kScan, kUpdate, kOps };
static const char* kOpName[] = {"get", "scan", "update"};

struct ThreadStats {
  std::mutex mu;
  Hist h[kOps];
  void Add(Op o, uint64_t ns) { std::lock_guard<std::mutex> l(mu); h[o].Add(ns); }
};

// ----------------------------------------------------------------- engines

using Gauges = std::map<std::string, double>;

struct Worker {  // one per thread
  virtual ~Worker() = default;
  virtual void Put(uint64_t id, const char* val) = 0;
  virtual void Get(uint64_t id) = 0;                 // checks the value
  virtual void Scan(uint64_t id, uint64_t len) = 0;  // checks every value
};

struct Engine {
  virtual ~Engine() = default;
  virtual void Open(bool create) = 0;
  virtual void Close() = 0;
  virtual std::unique_ptr<Worker> NewWorker() = 0;
  virtual void Settle() = 0;           // after loading: finish all work
  // After the last update: save what is only in memory, without waiting for
  // other background work. Otherwise reopening would do it, and in RocksDB
  // that starts new compactions during the reads of a rested run.
  virtual void Save() = 0;
  // Before the reads: start with an empty cache and counters at zero. By
  // default the database is closed and opened again.
  virtual void Cold() { Close(); Open(false); }
  virtual bool Quiet() = 0;            // no background work left
  virtual void ReadsStart() {}         // the workload has shifted to reads
  virtual void ReadsEnd() {}           // wait for anything ReadsStart began
  virtual Gauges Sample() = 0;
  virtual std::string Report() { return ""; }
  virtual std::string Version() = 0;
};

static void RCheck(const rocksdb::Status& s, const char* what) {
  if (!s.ok()) Die(std::string("RocksDB ") + what + ": " + s.ToString());
}

struct ReasonCounter : rocksdb::EventListener {
  std::mutex mu;
  std::map<int, uint64_t> n;
  void OnCompactionCompleted(rocksdb::DB*,
                             const rocksdb::CompactionJobInfo& i) override {
    std::lock_guard<std::mutex> l(mu);
    n[(int)i.compaction_reason]++;
  }
  void Clear() { std::lock_guard<std::mutex> l(mu); n.clear(); }
  uint64_t Get(rocksdb::CompactionReason r) {
    std::lock_guard<std::mutex> l(mu);
    auto it = n.find((int)r);
    return it == n.end() ? 0 : it->second;
  }
  uint64_t Total() {
    std::lock_guard<std::mutex> l(mu);
    uint64_t t = 0;
    for (auto& p : n) t += p.second;
    return t;
  }
};

struct RocksEngine : Engine {
  bool universal, read_triggered;
  std::unique_ptr<rocksdb::DB> db;
  std::shared_ptr<rocksdb::Statistics> stats;
  std::shared_ptr<ReasonCounter> reasons;
  std::shared_ptr<rocksdb::Cache> cache;
  std::thread cleaner;
  std::atomic<bool> cleaning{false};
  RocksEngine(bool u, bool r) : universal(u), read_triggered(r) {}

  double size_ratio = 10;  // how much bigger each level is (RocksDB's default)
  // Universal only: extra space allowed before everything is merged, in percent
  // of the live data (200 is RocksDB's default).
  unsigned space_limit = 200;
  virtual void Adjust(rocksdb::Options*) {}
  void Open(bool create) override {
    rocksdb::Options o;
    o.create_if_missing = create;
    o.error_if_exists = create;
    o.compaction_style = universal ? rocksdb::kCompactionStyleUniversal
                                   : rocksdb::kCompactionStyleLevel;
    o.compression = rocksdb::kNoCompression;
    o.bottommost_compression = rocksdb::kNoCompression;
    o.write_buffer_size = cfg.memtable_mb << 20;
    o.max_background_jobs = (int)cfg.bg_jobs;
    o.use_direct_reads = cfg.direct;
    o.use_direct_io_for_flush_and_compaction = cfg.direct;
    if (cfg.bg_mbps)
      o.rate_limiter.reset(
          rocksdb::NewGenericRateLimiter((int64_t)cfg.bg_mbps << 20));
    o.max_bytes_for_level_multiplier = size_ratio;
    o.compaction_options_universal.max_size_amplification_percent = space_limit;
    if (read_triggered) {
      o.read_triggered_compaction_threshold = cfg.rt_threshold;
      o.max_compaction_trigger_wakeup_seconds = cfg.rt_wakeup;
    }
    stats = rocksdb::CreateDBStatistics();
    o.statistics = stats;
    reasons = std::make_shared<ReasonCounter>();
    o.listeners.push_back(reasons);
    rocksdb::BlockBasedTableOptions t;
    t.block_cache = cache = rocksdb::NewLRUCache(cfg.cache_mb << 20);
    t.filter_policy.reset(rocksdb::NewBloomFilterPolicy(10));
    t.cache_index_and_filter_blocks = true;
    t.pin_l0_filter_and_index_blocks_in_cache = true;
    // Split indexes and filters into small blocks. Universal compaction makes
    // very large files, and one whole index can be bigger than a cache shard,
    // so it would be read from disk again on every lookup.
    t.index_type = rocksdb::BlockBasedTableOptions::kTwoLevelIndexSearch;
    t.partition_filters = true;
    t.pin_top_level_index_and_filter = true;
    o.table_factory.reset(rocksdb::NewBlockBasedTableFactory(t));
    Adjust(&o);
    RCheck(rocksdb::DB::Open(o, cfg.db, &db), "open");
    // Asked of the database itself, so the log proves which policy is active.
    is_leveled = db->GetOptions().compaction_style == rocksdb::kCompactionStyleLevel;
    size_ratio = db->GetOptions().max_bytes_for_level_multiplier;
    space_limit = db->GetOptions().compaction_options_universal.max_size_amplification_percent;
  }
  bool is_leveled = false;
  void Close() override { RCheck(db->Close(), "close"); db.reset(); }

  struct W : Worker {
    rocksdb::DB* db;
    rocksdb::PinnableSlice val;
    char key[kKeyLen];
    explicit W(rocksdb::DB* d) : db(d) {}
    void Put(uint64_t id, const char* v) override {
      MakeKey(id, key);
      RCheck(db->Put(rocksdb::WriteOptions(), rocksdb::Slice(key, kKeyLen),
                     rocksdb::Slice(v, cfg.value_size)), "put");
    }
    void Get(uint64_t id) override {
      MakeKey(id, key);
      val.Reset();
      RCheck(db->Get(rocksdb::ReadOptions(), db->DefaultColumnFamily(),
                     rocksdb::Slice(key, kKeyLen), &val), "get");
      CheckRecord(id, key, kKeyLen, val.data(), val.size());
    }
    void Scan(uint64_t id, uint64_t len) override {
      MakeKey(id, key);
      std::unique_ptr<rocksdb::Iterator> it(
          db->NewIterator(rocksdb::ReadOptions()));
      uint64_t end = std::min(cfg.records, id + len), k = id;
      for (it->Seek(rocksdb::Slice(key, kKeyLen)); k < end && it->Valid();
           ++k) {
        CheckRecord(k, it->key().data(), it->key().size(), it->value().data(),
                    it->value().size());
        if (k + 1 < end) it->Next();
      }
      RCheck(it->status(), "scan");
      if (k != end) Die("scan ended early");
    }
  };
  std::unique_ptr<Worker> NewWorker() override {
    return std::make_unique<W>(db.get());
  }
  uint64_t Prop(const std::string& p) {
    uint64_t v = 0;
    if (!db->GetIntProperty(p, &v)) Die("missing RocksDB property " + p);
    return v;
  }
  void Settle() override {
    RCheck(db->Flush(rocksdb::FlushOptions()), "flush");
    RCheck(db->WaitForCompact(rocksdb::WaitForCompactOptions()), "wait");
  }
  void Save() override {
    rocksdb::FlushOptions f;
    f.allow_write_stall = true;  // else it may wait for compaction to catch up
    RCheck(db->Flush(f), "flush");
  }
  // Closing would cut off running compactions, and they would start again
  // differently. So stay open and only empty the cache. The small index parts
  // pinned by open files stay.
  // Switching policy is the exception: RocksDB can only do that when opening,
  // so cutting off running compactions is part of what switching costs.
  void Cold() override {
    if (cfg.state == "switch") {
      Close();
      universal = false;
      Open(false);
      return;
    }
    cache->EraseUnRefEntries();
    RCheck(stats->Reset(), "reset counters");
    reasons->Clear();
  }
  void ReadsStart() override {
    if (cfg.state != "cleanup") return;
    cleaning = true;
    cleaner = std::thread([this] {
      auto a = Clock::now();
      rocksdb::CompactRangeOptions c;
      c.max_subcompactions = (uint32_t)cfg.bg_jobs;  // use the whole machine
      c.bottommost_level_compaction =
          rocksdb::BottommostLevelCompaction::kForceOptimized;
      RCheck(db->CompactRange(c, nullptr, nullptr), "cleanup");
      cleanup_secs = Secs(a, Clock::now());
      cleaning = false;
    });
  }
  double cleanup_secs = 0;
  void ReadsEnd() override;
  bool Quiet() override {
    using P = rocksdb::DB::Properties;
    // kCompactionPending is not used: universal compaction can report it for
    // ever when it wants to compact but has nothing eligible to pick.
    return !Prop(P::kNumRunningCompactions) && !Prop(P::kNumRunningFlushes) &&
           !Prop(P::kMemTableFlushPending);
  }
  Gauges Sample() override {
    using P = rocksdb::DB::Properties;
    rocksdb::ColumnFamilyMetaData m;
    db->GetColumnFamilyMetaData(&m);
    double runs = 0, files = 0, l0 = 0;
    for (auto& l : m.levels) {
      files += l.files.size();
      if (l.level == 0) { l0 = l.files.size(); runs += l0; }
      else if (!l.files.empty()) runs++;
    }
    auto T = [&](uint32_t t) { return (double)stats->getTickerCount(t); };
    return {{"sorted_runs", runs}, {"l0_files", l0}, {"files", files},
        {"pending_compaction_bytes",
         (double)Prop(P::kEstimatePendingCompactionBytes)},
        {"running_compactions", (double)Prop(P::kNumRunningCompactions)},
        {"flush_bytes", T(rocksdb::FLUSH_WRITE_BYTES)},
        {"compact_write_bytes", T(rocksdb::COMPACT_WRITE_BYTES)},
        {"compact_read_bytes", T(rocksdb::COMPACT_READ_BYTES)},
        {"stall_micros", T(rocksdb::STALL_MICROS)},
        {"cache_hit", T(rocksdb::BLOCK_CACHE_HIT)},
        {"cache_miss", T(rocksdb::BLOCK_CACHE_MISS)},
        {"compactions", (double)reasons->Total()},
        {"read_triggered_compactions",
         (double)reasons->Get(rocksdb::CompactionReason::kReadTriggered)},
        {"cleanup_running", (double)cleaning}, {"is_leveled", (double)is_leveled},
        {"size_ratio", size_ratio}, {"space_limit", (double)space_limit}};
  }
  std::string Report() override {
    std::string s;
    db->GetProperty("rocksdb.stats", &s);
    return s;
  }
  std::string Version() override {
    return "RocksDB " + std::to_string(ROCKSDB_MAJOR) + "." +
           std::to_string(ROCKSDB_MINOR) + "." + std::to_string(ROCKSDB_PATCH);
  }
};

#ifdef HAVE_ARCE
// ArceKV has to be told the workload mix. It is told "mostly writes" until the
// reads start, then the true read mix: at once (arce-ontime) or hint_delay
// seconds late (arce-late). As its README advises, a thread recomputes its
// parameters from the live tree every second.
struct ArceEngine : RocksEngine {
  using Controller = rocksdb::ArceDynamicCompaction::ArceCompactionController;
  using Tree = rocksdb::ArceDynamicCompaction::TreeState;
  bool late;
  std::shared_ptr<Controller> ctl;
  std::thread refresher;
  std::atomic<bool> stop{false}, reading{false}, hinted{false};
  std::atomic<double> refresh_ms{0};
  Clock::time_point read_start;
  explicit ArceEngine(bool l) : RocksEngine(false, false), late(l) {}

  void Adjust(rocksdb::Options* o) override {
    // Same settings as the authors' example program, except the shared ones.
    ctl = std::make_shared<Controller>();
    ctl->enable_dynamic_parameter_selection = false;
    ctl->SetBufferSize((int64_t)(cfg.memtable_mb << 20));
    ctl->SetEntrySize((int64_t)(kKeyLen + cfg.value_size));
    ctl->SetWorkloadProportions(0.01, 0.99, 0.01);
    ctl->SetMc({100, 1000000});
    o->compaction_style = rocksdb::kCompactionStyleArce;
    o->arce_compaction_controller = ctl;
    // The authors say it is meant for one compaction at a time.
    o->max_background_compactions = 1;
    o->max_background_flushes = 1;
    o->max_write_buffer_number = 4;
    o->level0_file_num_compaction_trigger = 1000000;
    o->level0_slowdown_writes_trigger = 1000000;
    o->level0_stop_writes_trigger = 1000000;
  }
  // Follows BuildTreeState in ArceKV's examples (Apache 2.0).
  Tree Runs() {
    std::vector<rocksdb::LiveFileMetaData> files;
    db->GetLiveFilesMetaData(&files);
    std::map<int, std::map<uint64_t, int64_t, std::greater<uint64_t>>> by;
    Tree t;
    int max_level = 0;
    for (auto& f : files) {
      uint64_t run = f.level == 0 || f.sorted_run_id == 0 ? f.file_number
                                                          : f.sorted_run_id;
      by[f.level][run] += (int64_t)f.size;
      max_level = std::max(max_level, f.level);
    }
    t.level_runs.resize(max_level + 1);
    for (auto& [level, runs] : by) {
      for (auto& [id, size] : runs) t.level_runs[level].push_back(size);
      if (level)
        std::sort(t.level_runs[level].begin(), t.level_runs[level].end(),
                  std::greater<int64_t>());
      t.total_runs += (int)runs.size();
      t.max_level_runs = std::max(t.max_level_runs, (int)runs.size());
    }
    return t;
  }
  void Refresh() {
    Tree t = Runs();
    if (!t.total_runs) return;
    auto a = Clock::now();
    auto [r, u, p] = ctl->GetWorkload();
    ctl->SetMc(rocksdb::ArceDynamicCompaction::FindBestMcParallel(
        t, ctl->buffer_size, r, u, p, ctl->wait_io, ctl->mc_search_len,
        ctl->remaining_window_cnt, ctl->parallel_factor));
    ctl->latest_run_num.store(t.total_runs);
    refresh_ms = Secs(a, Clock::now()) * 1000;
  }
  void Open(bool create) override {
    RocksEngine::Open(create);
    stop = reading = hinted = false;
    refresher = std::thread([this] {
      while (!stop) {
        if (reading && !hinted &&
            (!late || Secs(read_start, Clock::now()) >= cfg.hint_delay)) {
          const double scan = cfg.scan_pct / 100.0;
          ctl->SetWorkloadProportions(scan, 0.01, 1 - scan);
          hinted = true;
        }
        Refresh();
        // Without writes nothing makes RocksDB look for work, so ask it to.
        if (hinted)
          RCheck(db->EnableAutoCompaction({db->DefaultColumnFamily()}), "wake");
        for (int i = 0; i < 20 && !stop && (hinted || !reading || late); i++)
          std::this_thread::sleep_for(std::chrono::milliseconds(50));
      }
    });
  }
  void Close() override {
    stop = true;
    refresher.join();
    RocksEngine::Close();
  }
  void ReadsStart() override { read_start = Clock::now(); reading = true; }
  Gauges Sample() override {
    Gauges g = RocksEngine::Sample();
    auto mc = ctl->GetMc();
    g["sorted_runs"] = Runs().total_runs;
    g["arce_m"] = mc.first;
    g["arce_c"] = mc.second;
    g["arce_read_hint"] = hinted;
    g["arce_refresh_ms"] = refresh_ms;
    return g;
  }
  std::string Version() override {
    return "ArceKV dev 39086d62, " + RocksEngine::Version();
  }
};
#endif

static void WCheck(int r, const char* what) {
  if (r) Die(std::string("WiredTiger ") + what + ": " + wiredtiger_strerror(r));
}

struct WtEngine : Engine {
  WT_CONNECTION* conn = nullptr;
  WT_SESSION* stat_session = nullptr;
  std::string leaf_page;   // empty: WiredTiger's default, 32KB
  double leaf_page_kb = 0;  // as the table itself reports it

  void Open(bool create) override {
    // Log on but not synced per write, like RocksDB's default. The 60 s
    // checkpoint and four eviction threads follow MongoDB's settings.
    std::string c = "cache_size=" + std::to_string(cfg.cache_mb) +
        "MB,statistics=(fast),log=(enabled=true,file_max=100MB),"
        "transaction_sync=(enabled=false),checkpoint=(wait=60),"
        "eviction=(threads_min=4,threads_max=4),session_max=200";
    if (create) c += ",create,exclusive";
    if (cfg.direct) c += ",direct_io=[data]";
    if (create) fs::create_directories(cfg.db);
    WCheck(wiredtiger_open(cfg.db.c_str(), nullptr, c.c_str(), &conn), "open");
    WCheck(conn->open_session(conn, nullptr, nullptr, &stat_session), "session");
    if (create)
      WCheck(stat_session->create(stat_session, "table:t",
                                  ("key_format=u,value_format=u" +
                                   (leaf_page.empty() ? "" : ",leaf_page_max=" + leaf_page)).c_str()),
             "create");
    WT_CURSOR* m;
    const char* v;
    WCheck(stat_session->open_cursor(stat_session, "metadata:create", nullptr,
                                     nullptr, &m), "metadata");
    m->set_key(m, "file:t.wt");
    WCheck(m->search(m), "metadata search");
    WCheck(m->get_value(m, &v), "metadata value");
    std::string meta = v;
    WCheck(m->close(m), "metadata close");
    size_t at = meta.find("leaf_page_max=");
    if (at == std::string::npos) Die("page size not in WiredTiger's metadata");
    at += 14;
    size_t end = 0;
    leaf_page_kb = std::stod(meta.substr(at), &end);
    if (meta.compare(at + end, 2, "KB")) leaf_page_kb /= 1024;  // given in bytes
  }
  void Close() override {
    WCheck(conn->close(conn, nullptr), "close");
    conn = nullptr;
  }

  struct W : Worker {
    WT_SESSION* s;
    WT_CURSOR* c;
    char key[kKeyLen];
    explicit W(WT_CONNECTION* conn) {
      WCheck(conn->open_session(conn, nullptr, nullptr, &s), "session");
      WCheck(s->open_cursor(s, "table:t", nullptr, "overwrite=true", &c),
             "cursor");
    }
    ~W() override { WCheck(s->close(s, nullptr), "session close"); }
    void SetKey(uint64_t id) {
      MakeKey(id, key);
      WT_ITEM k{};
      k.data = key;
      k.size = kKeyLen;
      c->set_key(c, &k);
    }
    void Put(uint64_t id, const char* v) override {
      int r;
      do {
        SetKey(id);
        WT_ITEM i{};
        i.data = v;
        i.size = cfg.value_size;
        c->set_value(c, &i);
        r = c->insert(c);
      } while (r == WT_ROLLBACK);
      WCheck(r, "insert");
    }
    void Check(uint64_t id) {
      WT_ITEM k, v;
      WCheck(c->get_key(c, &k), "get_key");
      WCheck(c->get_value(c, &v), "get_value");
      CheckRecord(id, (const char*)k.data, k.size, (const char*)v.data, v.size);
    }
    void Get(uint64_t id) override {
      int r;
      do { SetKey(id); r = c->search(c); } while (r == WT_ROLLBACK);
      WCheck(r, "search");
      Check(id);
      WCheck(c->reset(c), "reset");
    }
    void Scan(uint64_t id, uint64_t len) override {
      int r;
      do { SetKey(id); r = c->search(c); } while (r == WT_ROLLBACK);
      WCheck(r, "search");
      uint64_t end = std::min(cfg.records, id + len);
      for (uint64_t k = id; k < end; k++) {
        Check(k);
        if (k + 1 < end) WCheck(c->next(c), "next");
      }
      WCheck(c->reset(c), "reset");
    }
  };
  std::unique_ptr<Worker> NewWorker() override {
    return std::make_unique<W>(conn);
  }
  void Settle() override {
    WCheck(stat_session->checkpoint(stat_session, nullptr), "checkpoint");
  }
  void Save() override { Settle(); }
  std::map<int, double> Stats(const std::vector<int>& ids) {
    WT_CURSOR* c;
    WCheck(stat_session->open_cursor(stat_session, "statistics:", nullptr,
                                     nullptr, &c), "stats");
    std::map<int, double> out;
    for (int id : ids) {
      const char *d, *p;
      int64_t v;
      c->set_key(c, id);
      WCheck(c->search(c), "stat search");
      WCheck(c->get_value(c, &d, &p, &v), "stat value");
      out[id] = (double)v;
    }
    WCheck(c->close(c), "stats close");
    return out;
  }
  bool Quiet() override {
    auto s = Stats({WT_STAT_CONN_CACHE_BYTES_DIRTY});
    return s[WT_STAT_CONN_CACHE_BYTES_DIRTY] < 1 << 20;
  }
  Gauges Sample() override {
    auto s = Stats({WT_STAT_CONN_CACHE_BYTES_DIRTY,
        WT_STAT_CONN_CACHE_BYTES_INUSE, WT_STAT_CONN_BLOCK_BYTE_WRITE,
        WT_STAT_CONN_BLOCK_BYTE_READ, WT_STAT_CONN_CHECKPOINTS_TOTAL_SUCCEED});
    return {{"cache_dirty_bytes", s[WT_STAT_CONN_CACHE_BYTES_DIRTY]},
        {"cache_used_bytes", s[WT_STAT_CONN_CACHE_BYTES_INUSE]},
        {"block_write_bytes", s[WT_STAT_CONN_BLOCK_BYTE_WRITE]},
        {"block_read_bytes", s[WT_STAT_CONN_BLOCK_BYTE_READ]},
        {"checkpoints", s[WT_STAT_CONN_CHECKPOINTS_TOTAL_SUCCEED]},
        {"leaf_page_kb", leaf_page_kb}};
  }
  std::string Version() override {
    return wiredtiger_version(nullptr, nullptr, nullptr);
  }
};

static std::unique_ptr<Engine> MakeEngine() {
  if (cfg.engine == "rocksdb-leveled")
    return std::make_unique<RocksEngine>(false, false);
  if (cfg.engine == "rocksdb-endure") {  // leveled, size ratio from endure/tune.py
    auto e = std::make_unique<RocksEngine>(false, false);
    e->size_ratio = 6;
    return e;
  }
  if (cfg.engine == "rocksdb-readtrig")
    return std::make_unique<RocksEngine>(false, true);
  if (cfg.engine == "rocksdb-universal")
    return std::make_unique<RocksEngine>(true, false);
  if (cfg.engine == "rocksdb-universal25") {  // merges everything far earlier
    auto e = std::make_unique<RocksEngine>(true, false);
    e->space_limit = 25;
    return e;
  }
  if (cfg.engine == "wiredtiger-4k") {  // pages the size of RocksDB's blocks
    auto e = std::make_unique<WtEngine>();
    e->leaf_page = "4KB";
    return e;
  }
#ifdef HAVE_ARCE
  if (cfg.engine == "arce-ontime") return std::make_unique<ArceEngine>(false);
  if (cfg.engine == "arce-late") return std::make_unique<ArceEngine>(true);
#endif
  if (cfg.engine == "wiredtiger") return std::make_unique<WtEngine>();
  Die("unknown engine " + cfg.engine);
}

// ------------------------------------------------------------- measurement

static void ProcessIo(double* rd, double* wr) {  // real disk traffic
  *rd = *wr = 0;
#ifdef __APPLE__
  rusage_info_v2 r{};
  if (!proc_pid_rusage(getpid(), RUSAGE_INFO_V2, (rusage_info_t*)&r)) {
    *rd = (double)r.ri_diskio_bytesread;
    *wr = (double)r.ri_diskio_byteswritten;
  }
#else
  std::ifstream f("/proc/self/io");
  std::string k;
  double v;
  while (f >> k >> v) {
    if (k == "read_bytes:") *rd = v;
    if (k == "write_bytes:") *wr = v;
  }
#endif
}

static double DirBytes() {
  double t = 0;
  std::error_code ec;
  for (auto& e : fs::directory_iterator(cfg.db, ec)) {
    auto x = e.path().extension();
    if (x != ".sst" && x != ".wt") continue;  // data files only, no logs
    auto n = e.file_size(ec);  // files may vanish while we look
    if (!ec) t += (double)n;
  }
  return t;
}

struct Csv {  // long format: phase,t,window,metric,value
  std::ofstream f;
  std::string phase;
  Clock::time_point t0 = Clock::now();
  void Row(double t, int w, const std::string& m, double v) {
    f << phase << ',' << t << ',' << w << ',' << m << ',' << v << '\n';
  }
};
static Csv csv;
static std::vector<std::string> g_json;  // summary entries

static void Note(const std::string& k, double v) {
  char b[64];
  snprintf(b, sizeof b, "%.12g", v);
  g_json.push_back("\"" + k + "\": " + b);
}

void RocksEngine::ReadsEnd() {
  if (!cleaner.joinable()) return;
  Note("cleanup_done_during_reads", !cleaning);
  cleaner.join();
  Note("cleanup_secs", cleanup_secs);
}

static void WriteHist(double t, int w, const Hist* h, const Hist* so_far) {
  for (int o = 0; o < kOps; o++) {
    if (!h[o].n) {  // nothing finished: a stall must show up as zero
      if (so_far[o].n) csv.Row(t, w, std::string(kOpName[o]) + "_ops", 0);
      continue;
    }
    std::string p = kOpName[o];
    csv.Row(t, w, p + "_ops", (double)h[o].n / w);
    csv.Row(t, w, p + "_mean_us", h[o].MeanUs());
    csv.Row(t, w, p + "_p50_us", h[o].PctUs(.50));
    csv.Row(t, w, p + "_p99_us", h[o].PctUs(.99));
    csv.Row(t, w, p + "_p999_us", h[o].PctUs(.999));
    csv.Row(t, w, p + "_max_us", h[o].max / 1000.0);
  }
}

// Runs fn(thread, stats, stop) on every thread and samples once a second.
static void RunPhase(
    const std::string& name, Engine* e, uint64_t secs,
    const std::function<void(uint64_t, ThreadStats&, std::atomic<bool>&)>& fn) {
  std::cerr << "  " << name << "..." << std::flush;
  csv.phase = name;
  const uint64_t T = cfg.threads;
  std::vector<ThreadStats> st(T);
  std::atomic<bool> stop{false};
  std::atomic<uint64_t> running{T};
  double r0, w0, r1, w1;
  ProcessIo(&r0, &w0);
  auto start = Clock::now();
  Hist total[kOps], win[kOps], one[kOps];
  std::vector<std::thread> th;
  for (uint64_t t = 0; t < T; t++)
    th.emplace_back([&, t] { fn(t, st[t], stop); running--; });
  uint64_t tick = 0;
  auto drain = [&] {
    for (auto& h : one) h.Clear();
    for (auto& s : st) {
      std::lock_guard<std::mutex> l(s.mu);
      for (int o = 0; o < kOps; o++) { one[o].Merge(s.h[o]); s.h[o].Clear(); }
    }
    for (int o = 0; o < kOps; o++) { win[o].Merge(one[o]); total[o].Merge(one[o]); }
  };
  while (running) {
    tick++;
    auto due = start + std::chrono::seconds(tick);
    while (running && Clock::now() < due)
      std::this_thread::sleep_for(std::chrono::milliseconds(5));
    if (Clock::now() < due) break;  // finished part-way through a second
    if (secs && tick >= secs) stop = true;
    drain();
    WriteHist(tick, 1, one, total);
    ProcessIo(&r1, &w1);
    csv.Row(tick, 1, "disk_read_bytes", r1 - r0);
    csv.Row(tick, 1, "disk_write_bytes", w1 - w0);
    for (auto& g : e->Sample()) csv.Row(tick, 1, g.first, g.second);
    if (tick % 10 == 0) {
      WriteHist(tick, 10, win, total);
      for (auto& h : win) h.Clear();
      csv.Row(tick, 10, "db_bytes", DirBytes());
    }
  }
  for (auto& t : th) t.join();
  double dur = Secs(start, Clock::now());
  drain();
  // What finished after the last full second, as a plain count (window 0).
  for (int o = 0; o < kOps; o++)
    if (one[o].n) csv.Row(dur, 0, std::string(kOpName[o]) + "_count", (double)one[o].n);
  ProcessIo(&r1, &w1);
  Note(name + "_secs", dur);
  Note(name + "_disk_read_bytes", r1 - r0);
  Note(name + "_disk_write_bytes", w1 - w0);
  Note(name + "_db_bytes", DirBytes());
  for (auto& g : e->Sample()) Note(name + "_end_" + g.first, g.second);
  for (int o = 0; o < kOps; o++) {
    if (!total[o].n) continue;
    std::string p = name + "_" + kOpName[o];
    Note(p + "_count", (double)total[o].n);
    Note(p + "_mean_us", total[o].MeanUs());
    Note(p + "_p50_us", total[o].PctUs(.50));
    Note(p + "_p99_us", total[o].PctUs(.99));
    Note(p + "_p999_us", total[o].PctUs(.999));
  }
  std::cerr << " " << dur << " s" << std::endl;
}

static uint64_t Ns(Clock::time_point a) {
  return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - a)
      .count();
}

static void Load(Engine* e, bool final_versions) {
  RunPhase("load", e, 0, [&](uint64_t t, ThreadStats& s, std::atomic<bool>&) {
    // One thread, in key order. Several loaders would mix their key ranges
    // and leave a different file layout on every run.
    if (t) return;
    auto w = e->NewWorker();
    std::vector<char> v(cfg.value_size);
    for (uint64_t k = 0; k < cfg.records; k++) {
      MakeValue(k, final_versions ? g_version[k] : 0, v.data());
      auto a = Clock::now();
      w->Put(k, v.data());
      s.Add(kUpdate, Ns(a));
    }
  });
  auto a = Clock::now();
  e->Settle();
  Note("load_settle_secs", Secs(a, Clock::now()));
}

static void Update(Engine* e) {
  RunPhase("write", e, 0, [&](uint64_t t, ThreadStats& s, std::atomic<bool>&) {
    auto w = e->NewWorker();
    UpdateStream us(t);
    std::vector<char> v(cfg.value_size);
    std::vector<uint32_t> ver(cfg.records / cfg.threads + 1);
    const double gap = cfg.write_rate ? 1.0 * cfg.threads / cfg.write_rate : 0;
    auto start = Clock::now();
    for (uint64_t i = 0, n = UpdatesFor(t); i < n; i++) {
      auto a = Clock::now();
      if (gap > 0) {  // time from when the update was due, so waiting counts
        auto due = start + std::chrono::duration_cast<Clock::duration>(
                               std::chrono::duration<double>(gap * i));
        if (a < due) std::this_thread::sleep_until(due);
        a = due;
      }
      uint64_t k = us.Next();
      MakeValue(k, ++ver[k / cfg.threads], v.data());
      w->Put(k, v.data());
      s.Add(kUpdate, Ns(a));
    }
  });
}

static void Rest(Engine* e) {
  std::cerr << "  rest..." << std::flush;
  csv.phase = "rest";
  auto a = Clock::now();
  double r0, w0, r1, w1;
  ProcessIo(&r0, &w0);
  uint64_t t = 0, quiet = 0;
  double quiet_at = -1;
  // Quiet must hold for 10 s in a row; the wait is at least rest_min.
  while (t < cfg.rest_max && (t < cfg.rest_min || quiet < 10)) {
    std::this_thread::sleep_until(a + std::chrono::seconds(++t));
    if (e->Quiet()) { if (!quiet++) quiet_at = t; }
    else { quiet = 0; quiet_at = -1; }
    ProcessIo(&r1, &w1);
    csv.Row(t, 1, "disk_read_bytes", r1 - r0);
    csv.Row(t, 1, "disk_write_bytes", w1 - w0);
    for (auto& g : e->Sample()) csv.Row(t, 1, g.first, g.second);
  }
  ProcessIo(&r1, &w1);
  Note("rest_secs", Secs(a, Clock::now()));
  Note("rest_quiet_at_secs", quiet_at);
  Note("rest_became_quiet", quiet >= 10);
  Note("rest_disk_write_bytes", w1 - w0);
  std::cerr << " " << t << " s" << std::endl;
}

static void Reads(Engine* e) {
  e->ReadsStart();
  RunPhase("read", e, cfg.read_secs,
           [&](uint64_t t, ThreadStats& s, std::atomic<bool>& stop) {
    auto w = e->NewWorker();
    KeyPicker pick(cfg.seed * 7000003 + 500 + t);
    Rng coin(cfg.seed * 9000011 + 900 + t);
    while (!stop) {
      uint64_t k = pick.Next();
      bool scan = coin.Next() % 100 < cfg.scan_pct;
      auto a = Clock::now();
      if (scan) w->Scan(k, cfg.scan_len);
      else w->Get(k);
      s.Add(scan ? kScan : kGet, Ns(a));
    }
  });
}

// Stops the run if the whole program was frozen, for example because the
// computer slept. Timings from such a run would be wrong.
static void WatchForPauses() {
  std::thread([] {
    auto last = Clock::now();
    for (;;) {
      std::this_thread::sleep_for(std::chrono::milliseconds(100));
      auto now = Clock::now();
      if (Secs(last, now) > 3)
        Die("the program was paused for " + std::to_string(Secs(last, now)) +
            " s, so this run is not valid");
      last = now;
    }
  }).detach();
}

int main(int argc, char** argv) {
  ParseArgs(argc, argv);
  WatchForPauses();
  if (fs::exists(cfg.db)) Die("database folder already exists: " + cfg.db);
  if (fs::exists(cfg.out + "/summary.json")) Die("results already in " + cfg.out);
  fs::create_directories(cfg.out);
  fs::create_directories(fs::absolute(cfg.db).parent_path());
  InitNoise();
  if (cfg.zipf > 0)
    for (uint64_t i = 1; i <= cfg.records; i++)
      g_zetan += 1.0 / std::pow((double)i, cfg.zipf);

  // Work out the final version of every record before touching the engine.
  g_version.assign(cfg.records, 0);
  for (uint64_t t = 0; t < cfg.threads; t++) {
    UpdateStream us(t);
    for (uint64_t i = 0, n = UpdatesFor(t); i < n; i++) g_version[us.Next()]++;
  }

  csv.f.open(cfg.out + "/samples.csv");
  csv.f.precision(12);
  csv.f << "phase,t,window,metric,value\n";
  auto e = MakeEngine();
  std::cerr << cfg.engine << " / " << cfg.state << " (" << e->Version() << ")"
            << std::endl;

  const bool fresh = cfg.state == "fresh";
  if (cfg.state == "switch" && cfg.engine != "rocksdb-universal")
    Die("switch goes from rocksdb-universal to leveled only");
  if (cfg.state == "cleanup" && cfg.engine.rfind("rocksdb-", 0))
    Die("cleanup needs RocksDB");
  e->Open(true);
  Load(e.get(), fresh);
  if (!fresh) {
    Update(e.get());
    auto s = Clock::now();
    e->Save();
    Note("save_secs", Secs(s, Clock::now()));  // part of recovery in "just"
  }
  if (cfg.state == "rested") Rest(e.get());
  std::string report = "==== before the reads ====\n" + e->Report();

  auto a = Clock::now();
  e->Cold();
  Note("cold_secs", Secs(a, Clock::now()));  // part of recovery
  Reads(e.get());
  e->ReadsEnd();
  report += "\n==== after reads ====\n" + e->Report();
  std::ofstream(cfg.out + "/engine_report.txt") << report;

  if (cfg.full_verify) {
    std::cerr << "  checking every record..." << std::flush;
    e->NewWorker()->Scan(0, cfg.records);
    std::cerr << " ok" << std::endl;
  }
  e->Close();
  csv.f.close();
  if (!csv.f) Die("could not write samples.csv");

  // Written last: a run without summary.json did not finish.
  std::ofstream j(cfg.out + "/summary.json");
  j << "{\n  \"engine\": \"" << cfg.engine << "\",\n  \"state\": \""
    << cfg.state << "\",\n  \"version\": \"" << e->Version() << "\",\n";
  j << "  \"command\": \"";
  for (int i = 1; i < argc; i++) j << (i > 1 ? " " : "") << argv[i];
  j << "\",\n";
#define F(x) j << "  \"cfg_" #x "\": " << cfg.x << ",\n"
  F(records); F(updates); F(value_size); F(threads); F(cache_mb);
  F(memtable_mb); F(bg_jobs); F(bg_mbps); F(write_rate); F(read_secs);
  F(scan_pct); F(scan_len); F(rest_min); F(rest_max); F(direct); F(seed);
  F(zipf); F(rt_threshold); F(rt_wakeup); F(full_verify); F(hint_delay);
#undef F
  for (size_t i = 0; i < g_json.size(); i++)
    j << "  " << g_json[i] << (i + 1 < g_json.size() ? ",\n" : "\n");
  j << "}\n";
  j.close();
  if (!j) Die("could not write summary.json");
}
