// INFRA shim for 01-pristine-pot-a-run (O4 Rank 2 fallback, declared INFRA).
//
// WHY THIS FILE EXISTS: upstream main.cpp (SeongJong-Yoo/structure-from-sherds-pp
// @9195c01) is GUI-only -- every post-BuildStep step (fine registration,
// CountResult/SaveAcc scoring, SaveResult, transform saving) runs only inside
// `while (!viewer->wasStopped())` on keyboard flags, and the PCL/VTK render
// path segfaults under Xvfb on Spartan (diag job 32976970: exit 139/134/139 on
// three GL env variants). So the pristine tree cannot score headless unmodified.
//
// FIDELITY: this file is upstream main.cpp with ONLY viewer/display statements
// removed -- no algorithm, threshold, weight, solver, or order change:
//   - dropped: viewer construction, keyboard callback + registration, viewer
//     setting calls, UpdateData/AddPointCloud/MeshTransform/TurnoffandReturn/
//     VisCurrentState/VisSwitchVariables/ObjVisualize/ReverseFine display calls,
//     and the wasStopped() loop itself;
//   - kept VERBATIM: data load, NO_BASE_INFO block, GT load, MakePointCloud/MakeMesh,
//     axis alignment + SurMove + CalculateFeatureAxisless + multi-axis block,
//     FeatureComp, PairwisePruning, StateManager::BuildStep, co-first check,
//     right_sherd init, and the straight-line space(1st)+f+s+g key sequence for
//     state 0 (the top-ranked assembly).
// The pinned tree is untouched (git status clean); this file lives outside it.
//
// TICKET 02 (barone-uneroded): optional runtime manifest mode. When SFS_MANIFEST
// is set and non-empty, the shard table, GT poses/graph, floor and output dir come
// from that file instead of class/data_path.h; when it is unset/empty the legacy
// compiled POT_A path runs exactly as before. Manifest rows are validated up front
// (exit 2, nothing written), every per-shard container is sized to N at runtime,
// dropped shards are logged with a reason, and the winning state is exported as
// status.txt + clusters.tsv beside the per-sherd T_<i>to_<i>.txt transforms. The
// dead uninitialised graph_dummy read is gone: CountResult never reads its graph
// argument (class/data_structure.cpp:999), so the zeroed matrix is enough.

#include <iostream>
#include "glog/logging.h"
#include <time.h>
#include <vector>
#include <fstream>
#include <algorithm>
#include <cstdlib>
#include <cmath>
#include <cerrno>
#include <climits>
#include <set>
#include <sstream>
#include <chrono>
#include <sys/stat.h>
#include <Eigen/Dense>
#include <Eigen/Core>
#include <boost/thread/thread.hpp>
#include <pcl/common/common_headers.h>
#include <pcl/features/normal_3d.h>
#include <pcl/io/pcd_io.h>
#include <pcl/io/obj_io.h>
#include <pcl/io/vtk_lib_io.h>
#include <pcl/io/impl/vtk_lib_io.hpp>
#include <pcl/console/parse.h>
#include <pcl/common/transforms.h>
#define _SILENCE_EXPERIMENTAL_FILESYSTEM_DEPRECATION_WARNING
#include <experimental/filesystem>
#include "ceres/ceres.h"
#include "class/data_path.h"
#include "class/data_structure.h"
#include "class/visualize.h"
#include "class/reconstruction.h"
#include "class/feature_matching.h"
#include "class/ranking_system.h"

#define TOP_k 5
#define BRANCH_b 3

//#define NO_RIM_INFO
#define NO_BASE_INFO

using namespace std;
using namespace Eigen;

// TICKET 332: the LCS window is a switch, not a constant (mirrors main.cpp:211).
// The join test (class/feature_matching.cpp:294) accepts a pair only when the LCS run along the
// two edge lines is LONGER than the window, so the window is a physical length expressed in
// dots: 6 dots at the shipped 1.9 mm sampling is ~12.6 mm, and 12 dots at the doubled 0.95 mm
// sampling keeps the same physical window (~12.4 mm) while the sampling doubles.
// SFS_LCS_WINDOW unset or unparseable -> MINIMUM_NUMBER, i.e. today's behaviour, byte for byte.
// MINIMUM_NUMBER itself is deliberately NOT changed: it also gates registration at
// class/feature_matching.cpp:1015 and :1045 (dummy_inlier > MINIMUM_NUMBER / 2).
static int ReadLcsWindowFromEnv()
{
	int window = MINIMUM_NUMBER;
	const char* raw = std::getenv("SFS_LCS_WINDOW");
	if (raw == NULL || *raw == '\0')
		return window;
	char* end = NULL;
	const long parsed = std::strtol(raw, &end, 10);
	if (end == raw || (end != NULL && *end != '\0') || parsed < 1 || parsed > 1000) {
		cout << "[LCS-332] SFS_LCS_WINDOW='" << raw << "' is not a positive integer <= 1000; "
		     << "using MINIMUM_NUMBER=" << MINIMUM_NUMBER << endl;
		return window;
	}
	return static_cast<int>(parsed);
}

// TICKET 337: search width as a switch pair (top-N states kept, s_ branches explored per
// state). Read here and handed to StateManager; the library #defines are not touched, so
// unset is exactly TOP_k / BRANCH_b.
static int ReadWidthFromEnv(const char* name, int fallback, int lo, int hi)
{
	const char* raw = std::getenv(name);
	if (raw == NULL || *raw == '\0') return fallback;
	char* end = NULL;
	const long parsed = std::strtol(raw, &end, 10);
	if (end == raw || (end != NULL && *end != '\0') || parsed < lo || parsed > hi) {
		cout << "[SFS-337] " << name << "='" << raw << "' is not an integer in [" << lo << "," << hi
			<< "]; using " << fallback << endl;
		return fallback;
	}
	return static_cast<int>(parsed);
}

//############################## SFS_MANIFEST runtime loader ##############################//
// One SHARD row of the manifest. slot is 0-based and doubles as the vector index.
struct ManifestShard {
	ManifestShard() : slot(0), eligible(true), surface_fr("NONE"), gt_t("NONE") {}
	int slot;
	string uuid;
	bool eligible;
	string reason;
	string breakline_pcd;
	string mesh_obj;
	string axis_xyz;
	string surface_in;
	string surface_out;
	string surface_fr;
	string gt_t;
};

struct Manifest {
	Manifest() : gt_graph("NONE"), floor_pts(50), has_gt(false) {}
	string output_dir;
	string gt_graph;
	int floor_pts;
	bool has_gt;
	MatrixXd gt_matrix;
	vector<ManifestShard> shards;
};

// The one failure mode of manifest mode: say why on stderr and exit 2 before any output exists.
static void ManifestFail(const string& message)
{
	cerr << "SFS-MANIFEST: " << message << endl;
	exit(2);
}

static string Trim(const string& text)
{
	const size_t begin = text.find_first_not_of(" \t\r\n");
	if (begin == string::npos) return "";
	const size_t end = text.find_last_not_of(" \t\r\n");
	return text.substr(begin, end - begin + 1);
}

static vector<string> SplitTab(const string& line)
{
	vector<string> fields;
	string current;
	for (size_t i = 0; i < line.size(); i++) {
		if (line[i] == '\t') {
			fields.push_back(current);
			current.clear();
		} else {
			current += line[i];
		}
	}
	fields.push_back(current);
	return fields;
}

static bool ParseIntStrict(const string& text, long& value)
{
	if (text.empty()) return false;
	char* end = NULL;
	errno = 0;
	const long parsed = std::strtol(text.c_str(), &end, 10);
	if (errno != 0 || end == text.c_str() || *end != '\0') return false;
	value = parsed;
	return true;
}

static bool ParseDoubleStrict(const string& text, double& value)
{
	if (text.empty()) return false;
	char* end = NULL;
	errno = 0;
	const double parsed = std::strtod(text.c_str(), &end);
	if (errno != 0 || end == text.c_str() || *end != '\0') return false;
	if (!std::isfinite(parsed)) return false;
	value = parsed;
	return true;
}

static void RequireReadableFile(const string& path, const string& what, int slot)
{
	if (path.empty() || path == "NONE")
		ManifestFail(what + " is missing for shard " + std::to_string(slot));
	struct stat st;
	if (stat(path.c_str(), &st) != 0 || !S_ISREG(st.st_mode))
		ManifestFail(what + " is not a readable regular file: '" + path
			+ "' (shard " + std::to_string(slot) + ")");
	ifstream probe(path.c_str());
	if (!probe.is_open())
		ManifestFail(what + " does not exist or cannot be opened: '" + path
			+ "' (shard " + std::to_string(slot) + ")");
}

// ReadAxis needs at least one 6-double row; a file that yields none silently empties the axis
// and would otherwise be dropped later as empty_axis instead of failing as malformed input.
static void ValidateAxisFile(const string& path, int slot)
{
	ifstream in(path.c_str());
	if (!in.is_open())
		ManifestFail("axis_xyz cannot be opened: '" + path + "' (shard " + std::to_string(slot) + ")");
	// Mirror ReadAxis exactly: it streams 6 doubles at a time, ignoring line breaks.
	double values[6];
	int valid_rows = 0;
	while (in >> values[0] >> values[1] >> values[2] >> values[3] >> values[4] >> values[5]) {
		bool ok = true;
		for (int i = 0; i < 6; i++) {
			if (!std::isfinite(values[i])) ok = false;
		}
		if (ok) valid_rows++;
	}
	if (valid_rows < 1)
		ManifestFail("axis_xyz has no valid 6-double row: '" + path
			+ "' (shard " + std::to_string(slot) + ")");
}

static MatrixXd ParseGtGraph(const string& path, int n)
{
	ifstream in(path.c_str());
	if (!in.is_open())
		ManifestFail("GT_GRAPH does not exist or cannot be opened: '" + path + "'");
	MatrixXd graph(n, n);
	int row = 0;
	string line;
	while (getline(in, line)) {
		if (!line.empty() && line[line.size() - 1] == '\r') line.erase(line.size() - 1);
		if (Trim(line).empty())
			ManifestFail("GT_GRAPH has a blank line at row " + std::to_string(row));
		if (row >= n)
			ManifestFail("GT_GRAPH has more than N=" + std::to_string(n) + " rows");
		istringstream ss(line);
		for (int col = 0; col < n; col++) {
			double value = 0.0;
			if (!(ss >> value))
				ManifestFail("GT_GRAPH row " + std::to_string(row) + " has fewer than N="
					+ std::to_string(n) + " values");
			if (!std::isfinite(value))
				ManifestFail("GT_GRAPH row " + std::to_string(row) + " has a non-finite value");
			graph(row, col) = value;
		}
		string extra;
		if (ss >> extra)
			ManifestFail("GT_GRAPH row " + std::to_string(row) + " has more than N="
				+ std::to_string(n) + " values");
		row++;
	}
	if (row != n)
		ManifestFail("GT_GRAPH has " + std::to_string(row) + " rows, expected N="
			+ std::to_string(n));
	return graph;
}

// Trans::Read consumes num-1 rows of a num-line file (class/data_structure.cpp:683), so a GT_T
// file must be exactly 4 lines with the identity last row: extra lines would read out of bounds.
static void ValidateGtT(const string& path, int slot)
{
	ifstream in(path.c_str());
	if (!in.is_open())
		ManifestFail("gt_t does not exist or cannot be opened: '" + path
			+ "' (shard " + std::to_string(slot) + ")");
	vector<string> lines;
	string line;
	while (getline(in, line)) {
		if (!line.empty() && line[line.size() - 1] == '\r') line.erase(line.size() - 1);
		lines.push_back(line);
	}
	if (lines.size() != 4)
		ManifestFail("gt_t must be exactly 4 non-empty lines (got " + std::to_string(lines.size())
			+ ", no trailing blank lines): '" + path + "' (shard " + std::to_string(slot) + ")");
	double m[4][4];
	for (int r = 0; r < 4; r++) {
		if (Trim(lines[r]).empty())
			ManifestFail("gt_t line " + std::to_string(r + 1) + " is blank: '" + path + "'");
		istringstream ss(lines[r]);
		for (int c = 0; c < 4; c++) {
			if (!(ss >> m[r][c]))
				ManifestFail("gt_t line " + std::to_string(r + 1) + " has fewer than 4 values: '"
					+ path + "'");
			if (!std::isfinite(m[r][c]))
				ManifestFail("gt_t has a non-finite value: '" + path + "'");
		}
		string extra;
		if (ss >> extra)
			ManifestFail("gt_t line " + std::to_string(r + 1) + " has more than 4 values: '"
				+ path + "'");
	}
	const double eps = 1e-6;
	if (fabs(m[3][0]) > eps || fabs(m[3][1]) > eps
		|| fabs(m[3][2]) > eps || fabs(m[3][3] - 1.0) > eps)
		ManifestFail("gt_t row 4 must be [0,0,0,1] within 1e-6: '" + path + "'");
	const double det = m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
		- m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
		+ m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
	if (fabs(det - 1.0) > 1e-2)
		ManifestFail("gt_t rotation determinant must be within 1e-2 of +1 (got "
			+ std::to_string(det) + "): '" + path + "'");
}

static bool EnsureDir(const string& dir)
{
	if (dir.empty()) return false;
	string current;
	for (size_t i = 0; i < dir.size(); i++) {
		current += dir[i];
		if (dir[i] != '/' && i + 1 != dir.size()) continue;
		string piece = current;
		while (piece.size() > 1 && piece[piece.size() - 1] == '/') piece.erase(piece.size() - 1);
		if (piece.empty() || piece == "/") continue;
		if (mkdir(piece.c_str(), 0777) != 0 && errno != EEXIST) return false;
	}
	return true;
}

static string EnsureTrailingSlash(const string& dir)
{
	if (!dir.empty() && dir[dir.size() - 1] == '/') return dir;
	return dir + "/";
}

static double ElapsedSeconds(const std::chrono::steady_clock::time_point& start)
{
	return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
}

static int CountTrue(const vector<bool>& flags)
{
	int count = 0;
	for (size_t i = 0; i < flags.size(); i++) if (flags[i]) count++;
	return count;
}

static void WriteStatus(const string& out_dir, const string& state, int n_shards,
	int n_admitted, int n_clusters, double state_score, double elapsed_s)
{
	ofstream out((out_dir + "/status.txt").c_str(), ios::out | ios::trunc);
	if (!out) {
		cerr << "SFS-MANIFEST: cannot write status.txt in '" << out_dir << "'" << endl;
		std::exit(1);
	}
	out << "state=" << state << "\n"
		<< "n_shards=" << n_shards << "\n"
		<< "n_admitted=" << n_admitted << "\n"
		<< "n_clusters=" << n_clusters << "\n"
		<< "state_score=" << state_score << "\n"
		<< "elapsed_s=" << elapsed_s << "\n";
	out.flush();
	if (!out.good()) {
		cerr << "SFS-MANIFEST: failed flushing status.txt in '" << out_dir << "'" << endl;
		std::exit(1);
	}
}

static void WriteClusters(const string& out_dir, const vector<ManifestShard>& shards,
	const vector<bool>& admitted, const vector<string>& drop_reason,
	const vector<int>& cluster_id, const vector<int>& root_slot,
	const vector<double>& graph_score, const vector<string>& transform_file)
{
	ofstream out((out_dir + "/clusters.tsv").c_str(), ios::out | ios::trunc);
	if (!out) {
		cerr << "SFS-MANIFEST: cannot write clusters.tsv in '" << out_dir << "'" << endl;
		std::exit(1);
	}
	out << "cluster_id\troot_slot\tgraph_score\tslot\tuuid\tadmitted\tdrop_reason\ttransform_file\n";
	for (size_t i = 0; i < shards.size(); i++) {
		out << cluster_id[i] << '\t' << root_slot[i] << '\t' << graph_score[i] << '\t'
			<< i << '\t' << shards[i].uuid << '\t' << (admitted[i] ? 1 : 0) << '\t'
			<< drop_reason[i] << '\t' << transform_file[i] << '\n';
	}
	out.flush();
	if (!out.good()) {
		cerr << "SFS-MANIFEST: failed flushing clusters.tsv in '" << out_dir << "'" << endl;
		std::exit(1);
	}
}

// Parse and fully validate the manifest. Every error path exits 2 before the caller creates
// OUTPUT_DIR, so a malformed manifest writes nothing.
static Manifest ParseManifest(const string& path, bool axis_sign_requested)
{
	Manifest m;
	ifstream in(path.c_str());
	if (!in.is_open())
		ManifestFail("cannot open manifest '" + path + "'");
	bool have_version = false;
	bool have_output = false;
	set<string> seen_headers;
	string line;
	int lineno = 0;
	while (getline(in, line)) {
		lineno++;
		if (!line.empty() && line[line.size() - 1] == '\r') line.erase(line.size() - 1);
		const string trimmed = Trim(line);
		if (trimmed.empty() || trimmed[0] == '#') continue;
		vector<string> fields = SplitTab(line);
		const string key = Trim(fields[0]);
		if (key == "SHARD") {
			if (fields.size() != 12)
				ManifestFail("line " + std::to_string(lineno) + ": SHARD row has "
					+ std::to_string(fields.size()) + " fields, expected 12");
			ManifestShard s;
			long slot = 0;
			if (!ParseIntStrict(Trim(fields[1]), slot) || slot < 0 || slot > INT_MAX)
				ManifestFail("line " + std::to_string(lineno) + ": invalid slot '"
					+ Trim(fields[1]) + "'");
			s.slot = static_cast<int>(slot);
			s.uuid = Trim(fields[2]);
			if (s.uuid.empty())
				ManifestFail("line " + std::to_string(lineno) + ": empty uuid");
			const string eligible = Trim(fields[3]);
			if (eligible == "1") s.eligible = true;
			else if (eligible == "0") s.eligible = false;
			else ManifestFail("line " + std::to_string(lineno)
				+ ": eligible must be 0 or 1, got '" + eligible + "'");
			s.reason = Trim(fields[4]);
			s.breakline_pcd = Trim(fields[5]);
			s.mesh_obj = Trim(fields[6]);
			s.axis_xyz = Trim(fields[7]);
			s.surface_in = Trim(fields[8]);
			s.surface_out = Trim(fields[9]);
			s.surface_fr = Trim(fields[10]);
			s.gt_t = Trim(fields[11]);
			m.shards.push_back(s);
			continue;
		}
		if (key != "VERSION" && key != "OUTPUT_DIR" && key != "GT_GRAPH" && key != "FLOOR")
			ManifestFail("line " + std::to_string(lineno) + ": unknown key '" + key + "'");
		if (fields.size() != 2)
			ManifestFail("line " + std::to_string(lineno) + ": " + key
				+ " needs exactly one tab-separated value");
		if (seen_headers.count(key))
			ManifestFail("line " + std::to_string(lineno) + ": duplicate header '" + key + "'");
		seen_headers.insert(key);
		const string value = Trim(fields[1]);
		if (key == "VERSION") {
			if (value != "1")
				ManifestFail("unsupported VERSION '" + value + "' (only 1 is understood)");
			have_version = true;
		} else if (key == "OUTPUT_DIR") {
			if (value.empty()) ManifestFail("OUTPUT_DIR is empty");
			m.output_dir = value;
			have_output = true;
		} else if (key == "GT_GRAPH") {
			if (value.empty()) ManifestFail("GT_GRAPH is empty (use NONE for no ground truth)");
			m.gt_graph = value;
		} else {
			long floor = 0;
			if (!ParseIntStrict(value, floor) || floor < 1 || floor > 10000)
				ManifestFail("FLOOR must be an integer in [1,10000], got '" + value + "'");
			m.floor_pts = static_cast<int>(floor);
		}
	}
	if (!have_version) ManifestFail("missing required VERSION header");
	if (!have_output) ManifestFail("missing required OUTPUT_DIR header");
	if (m.shards.size() < 2)
		ManifestFail("at least 2 SHARD rows are required, got " + std::to_string(m.shards.size()));
	set<int> slots;
	set<string> uuids;
	for (size_t i = 0; i < m.shards.size(); i++) {
		if (!slots.insert(m.shards[i].slot).second)
			ManifestFail("duplicate slot " + std::to_string(m.shards[i].slot));
		if (!uuids.insert(m.shards[i].uuid).second)
			ManifestFail("duplicate uuid '" + m.shards[i].uuid + "'");
	}
	const int n = static_cast<int>(m.shards.size());
	for (int i = 0; i < n; i++) {
		if (!slots.count(i))
			ManifestFail("slots must be contiguous 0..N-1; missing slot " + std::to_string(i));
	}
	vector<ManifestShard> sorted(n);
	for (size_t i = 0; i < m.shards.size(); i++) sorted[m.shards[i].slot] = m.shards[i];
	m.shards = sorted;

	for (int i = 0; i < n; i++) {
		const ManifestShard& s = m.shards[i];
		if (!s.eligible) continue;
		RequireReadableFile(s.breakline_pcd, "breakline_pcd", s.slot);
		RequireReadableFile(s.mesh_obj, "mesh_obj", s.slot);
		RequireReadableFile(s.axis_xyz, "axis_xyz", s.slot);
		RequireReadableFile(s.surface_in, "surface_in", s.slot);
		RequireReadableFile(s.surface_out, "surface_out", s.slot);
		if (s.surface_fr != "NONE")
			RequireReadableFile(s.surface_fr, "surface_fr", s.slot);
		ValidateAxisFile(s.axis_xyz, s.slot);
	}

	m.has_gt = (m.gt_graph != "NONE");
	if (m.has_gt) {
		m.gt_matrix = ParseGtGraph(m.gt_graph, n);
		for (int i = 0; i < n; i++) {
			const ManifestShard& s = m.shards[i];
			if (!s.eligible) continue;
			if (s.gt_t.empty() || s.gt_t == "NONE")
				ManifestFail("GT_GRAPH is set but shard " + std::to_string(s.slot)
					+ " has no gt_t");
			ValidateGtT(s.gt_t, s.slot);
		}
	}
	if (axis_sign_requested && !m.has_gt)
		ManifestFail("SFS_AXIS_SIGN=1 requires GT_GRAPH (the sign guard reads ground truth)");
	return m;
}

int main(int argc, char** argv)
{
	const std::chrono::steady_clock::time_point wall_start = std::chrono::steady_clock::now();
	double calculation_time(0);
	int s_time(0), e_time(0);

	const char* manifest_env = std::getenv("SFS_MANIFEST");
	const bool manifest_mode = (manifest_env != NULL && *manifest_env != '\0');
	const string manifest_path = manifest_mode ? string(manifest_env) : string();

	// TICKET 335: both ranking switches are read once here; unset -> legacy, and both
	// banners are printed before any geometry is touched.
	InitSfsSwitches();

	// TICKET 332: the effective LCS window, printed once so every log states its own regime.
	const int lcs_window = ReadLcsWindowFromEnv();
	cout << "LCS window: " << lcs_window << endl;

	// TICKET 337: the search width, printed once so every log states its own regime.
	const int state_topk = ReadWidthFromEnv("SFS_TOPK", TOP_k, 1, 200);
	const int state_branch = ReadWidthFromEnv("SFS_BRANCH", BRANCH_b, 1, 200);
	cout << "state width: topk=" << state_topk << " branch=" << state_branch << endl;

	Manifest manifest;
	if (manifest_mode) {
		cout << "SFS_MANIFEST mode: " << manifest_path << endl;
		manifest = ParseManifest(manifest_path, g_sfs_axis_sign_requested);
		if (!EnsureDir(manifest.output_dir))
			ManifestFail("cannot create OUTPUT_DIR '" + manifest.output_dir + "'");
		cout << "manifest: N=" << manifest.shards.size()
			<< " output_dir=" << manifest.output_dir
			<< " floor=" << manifest.floor_pts
			<< " GT_GRAPH=" << manifest.gt_graph << endl;
	}

	const int N = manifest_mode ? static_cast<int>(manifest.shards.size()) : SHARD_NUMBER;
	int step_size = N;
	if (argv[1] != NULL) {
		step_size = std::atoi(argv[1]);
	}

	vector<Geom> shard(N);
	vector<Trans> GT_trans(N);
	MatrixXd GT_graph = MatrixXd::Zero(N, N);
	vector<bool> shard_on_off(N, true);
	vector<string> drop_reason(N, "ok");

	cout << "#################### Pottery Data load ####################" << endl;
	//#################### Pottery Data load ####################//
	int max_breakline_points(0);
	if (!manifest_mode) {
		for (int i = 0; i < N; i++) shard_on_off[i] = ::shard_on_off[i];
		for (int i = 0; i < N; i++) {
			shard[i].edge_line_.ReadAxis(axis_path[i]);
			if (shard[i].edge_line_.axis_point_.empty()) {
				shard_on_off[i] = false;
				continue;
			}
			// Consider multi-axis shards at the same time
			if (shard_on_off[i]) {
				shard[i].edge_line_.ReadPCDFileWithInfo(file_path[i]);
				if (shard[i].edge_line_.point_.cols() < 50) {
					shard_on_off[i] = false;
					shard[i].edge_line_.Remove();
					continue;
				}
				shard[i].edge_line_.CalculateLineNormal();
				int breakline_points = shard[i].edge_line_.point_.cols();
				max_breakline_points = max(max_breakline_points, breakline_points);
				shard[i].LoadSurface(surface_in[i], surface_out[i], surface_fr[i]);
				shard[i].is_matching_ = true;
				shard[i].sur_frac_.CalculateLineNormal();
			}
		}
	} else {
		for (int i = 0; i < N; i++) {
			const ManifestShard& m = manifest.shards[i];
			if (!m.eligible) {
				shard_on_off[i] = false;
				drop_reason[i] = "ineligible:" + m.reason;
				cout << "[DROPPED] shard " << i << " uuid=" << m.uuid
					<< " reason=" << drop_reason[i] << " points=0" << endl;
				continue;
			}
			shard[i].edge_line_.ReadAxis(m.axis_xyz);
			if (shard[i].edge_line_.axis_point_.empty()) {
				shard_on_off[i] = false;
				drop_reason[i] = "empty_axis";
				cout << "[DROPPED] shard " << i << " uuid=" << m.uuid
					<< " reason=" << drop_reason[i] << " points=0" << endl;
				continue;
			}
			shard[i].edge_line_.ReadPCDFileWithInfo(m.breakline_pcd);
			if (shard[i].edge_line_.point_.cols() < manifest.floor_pts) {
				const int points = shard[i].edge_line_.point_.cols();
				shard_on_off[i] = false;
				drop_reason[i] = "below_floor";
				shard[i].edge_line_.Remove();
				cout << "[DROPPED] shard " << i << " uuid=" << m.uuid
					<< " reason=" << drop_reason[i] << " points=" << points << endl;
				continue;
			}
			shard[i].edge_line_.CalculateLineNormal();
			const int breakline_points = shard[i].edge_line_.point_.cols();
			max_breakline_points = max(max_breakline_points, breakline_points);
			shard[i].LoadSurface(m.surface_in, m.surface_out,
				m.surface_fr == "NONE" ? string("") : m.surface_fr);
			shard[i].is_matching_ = true;
			shard[i].sur_frac_.CalculateLineNormal();
			drop_reason[i] = "ok";
		}
	}

	// TICKET 335: keep each piece's STORED axis direction, before AxisAlignment maps every
	// piece's axis onto +z. The sign guard needs it to measure the sign structure.
	vector<Vector3d> axis_orig(N, Vector3d::Zero());
	for (int i = 0; i < N; i++) {
		if (!shard[i].edge_line_.axis_norm_.empty()) {
			axis_orig[i] = shard[i].edge_line_.axis_norm_[0];
			if (axis_orig[i].norm() > 0) axis_orig[i].normalize();
		}
	}

#ifdef NO_RIM_INFO
	for (int i = 0; i < N; i++) {
		shard[i].edge_line_.is_seg_rim_ = false;
	}
#endif

#ifdef NO_BASE_INFO
	for (int i = 0; i < N; i++) {
		shard[i].edge_line_.is_seg_base_ = false;
	}
#endif

	cout << "#################### Ground Truth data load ####################" << endl;
	if (!manifest_mode) {
		for (int i = 0; i < N; i++) {
			for (int j = 0; j < N; j++)
				GT_graph(i, j) = 0;
		}
		int start_index(0);
		for (int i = 0; i < NUM_MIXED_SHERD; i++) {
			MatrixXd single_graph;
			ifstream myfile(gt_graph_path[i]);
			string str;
			vector<string> fileContents;
			stringstream ss;
			while (getline(myfile, str)) {
				fileContents.push_back(str);
			}
			int num_raw = fileContents.size();
			single_graph.resize(num_raw, num_raw);
			for (int j = 0; j < num_raw; j++) {
				ss << fileContents[j];
				for (int k = 0; k < num_raw; k++) {
					ss >> single_graph(j, k);
				}
				ss.clear();
			}
			//cout << single_graph << endl;

			for (int j = start_index; j < num_raw + start_index; j++) {
				GT_trans[j].Read(gt_T_path[j]);
				for (int k = start_index; k < num_raw + start_index; k++) {
					GT_graph(j, k) = single_graph(j - start_index, k - start_index);
				}
			}
			start_index += num_raw;
		}
	} else if (manifest.has_gt) {
		GT_graph = manifest.gt_matrix;
		for (int i = 0; i < N; i++) {
			if (manifest.shards[i].eligible)
				GT_trans[i].Read(manifest.shards[i].gt_t);
		}
	}

	//########## Remove excluded sherd information
	for (int i = 0; i < N; i++) {
		if (!shard_on_off[i]) {
			for (int j = 0; j < N; j++) {
				GT_graph(i, j) = 0;
				GT_graph(j, i) = 0;
			}
		}
	}
	// TICKET 337: the GT-joined piece table the state trace tags every priority entry with.
	// Filled only when the trace is on; class/* reads this table and never a GT file.
	if (g_sfs_state_trace) {
		g_sfs_tr_gt.assign(N, vector<char>(N, 0));
		for (int i = 0; i < N; i++)
			for (int j = 0; j < N; j++)
				g_sfs_tr_gt[i][j] = (GT_graph(i, j) > 0.0) ? 1 : 0;
	}
	cout << GT_graph << endl;

	// TICKET 335: the sign guard. It needs the GT poses (loaded just above) because a
	// piece's axis sign has no other reference at load. Refusal is one line and the whole
	// run falls back to the legacy folded axis test; the guard fraction is a stated
	// starting value (0.25), not a knob.
	if (g_sfs_axis_sign_requested) {
		double frac = 0.0;
		int np = 0;
		const bool ok = SignAxisGuard(axis_orig, GT_trans, GT_graph, 0.25, frac, np);
		g_sfs_axis_sign = ok;
		if (!ok)
			cout << "SIGN-AXIS: refused, axes are sign-arbitrary (" << (frac * 100.0)
			     << "% of pairs > 90 deg)" << endl;
		else
			cout << "SIGN-AXIS: accepted, axes are direction-consistent (" << (frac * 100.0)
			     << "% of pairs > 90 deg, n=" << np << " GT pairs)" << endl;
	}

	cout << "#################### Save initial state ####################" << endl;
	//#################### Save initial state ####################//
	vector<Visualize> pc_origin(N);
	for (int i = 0; i < N; i++) {
		if (shard_on_off[i]) {
			std::string pointName = "origin_" + std::to_string(i + 1);
			pc_origin[i].MakePointCloud(shard[i].edge_line_.point_, shard[i].edge_line_.normal_, pointName);
			pointName = "o_Mesh" + std::to_string(i + 1);
			string mesh_path = manifest_mode ? manifest.shards[i].mesh_obj : obj_path[i];
			pc_origin[i].MakeMesh(mesh_path, pointName);
		}
	}

	s_time = clock();

	cout << "#################### Change Axis symmetrix to z axis ####################" << endl;
	//#################### Change Axis symmetrix to z axis ####################//
	vector<Trans> T_axis(N);
	for (int i = 0; i < N; i++) {
		if (shard[i].is_matching_) {
			Matrix3d R_d = Matrix3d::Identity();
			Vector3d t_d = { 0, 0, 0 };
			T_axis[i].Set(R_d, t_d, i + 1, i + 1);

			// Align symmetric axis to z-axis
			AxisAlignment(shard[i].edge_line_, R_d, t_d);
			shard[i].SurMove(R_d, t_d, true);

			// (display-only UpdateData/AddPointCloud/MeshTransform dropped)
			T_axis[i].Input(R_d, t_d);		// Save transformation matrix to z-axis

			CalculateFeatureAxisless(shard[i]);

			//######## Multi axis
			int num_axis = shard[i].edge_line_.axis_norm_.size();
			if (num_axis > 1) {
				for (int j = 1; j < num_axis; j++) {
					Matrix3d R_a, R_i;
					Vector3d t_a, t_i;
					AxisAlignment(shard[i].edge_line_, R_a, t_a, j);
					CalculateFeatureAxisless(shard[i], j);
					R_i = R_a.inverse();
					t_i = -R_i * t_a;
					shard[i].MoveWOSurface(R_i, t_i);
				}
			}
		}
	}

	// TICKET 336: the per-piece axis alignment that every saved pose is composed with.
	if (g_sfs_stage_trace) {
		for (int i = 0; i < N; i++) {
			cout << "[SFS-336]\tAXIS\t" << (i + 1);
			SfsTraceMat(T_axis[i]);
			cout << endl;
		}
	}

	cout << "#################### Feature matching ####################" << endl;
	////#################### Feature matching ####################//
	list<LCSIndex> LCS_out;
	FeatureComp(shard, LCS_out, 25, lcs_window, 0);
	cout << "Total number : " << LCS_out.size() << endl;

	cout << "#################### Pairwise pruning ####################" << endl;
	PairwisePruning(shard, LCS_out);

	list<LCSIndex>::iterator iter = LCS_out.begin();
	cout << "Total number pruned : " << LCS_out.size() << endl;

	// TICKET 338 (Part A): every pruned candidate, with its placement error against GT in the
	// axis-aligned frame the search actually uses. G_axis = T_axis[y].GT[y]^-1.GT[x].T_axis[x]^-1
	// is the GT relative placement conjugated into the axis frame; rot is conjugation-invariant
	// and the breakline RMS is rigid-invariant, so these equal the original-frame PlaceErr numbers
	// (placeerr_check.py). GT is read here in the shim only; class/* never sees it. Measurement only.
	if (g_sfs_edge_trace && (!manifest_mode || manifest.has_gt)) {
		for (list<LCSIndex>::iterator ci = LCS_out.begin(); ci != LCS_out.end(); ++ci) {
			const int x = ci->shard_x_, y = ci->shard_y_;
			Matrix4d M, Ay, Ax, GTy_inv, GTx, Ax_inv;
			ci->trans_.Output(M);
			T_axis[y - 1].Output(Ay);
			T_axis[x - 1].Output(Ax);
			T_axis[x - 1].InvOut(Ax_inv);
			GT_trans[y - 1].InvOut(GTy_inv);
			GT_trans[x - 1].Output(GTx);
			Matrix4d G_axis = Ay * GTy_inv * GTx * Ax_inv;
			Matrix4d D = M * G_axis.inverse();
			double cc = (D.block<3, 3>(0, 0).trace() - 1.0) * 0.5;
			if (cc < -1.0) cc = -1.0;
			if (cc > 1.0) cc = 1.0;
			const double rot = acos(cc) * 180.0 / 3.14159265358979323846;
			double mat = -1.0;
			const MatrixXd& P = shard[x - 1].edge_line_.point_;
			if (P.cols() > 0) {
				double sum = 0.0; int n = 0;
				for (int c = 0; c < P.cols(); c++) {
					Vector3d p(P(0, c), P(1, c), P(2, c));
					Vector3d a = M.block<3, 3>(0, 0) * p + M.block<3, 1>(0, 3);
					Vector3d b = G_axis.block<3, 3>(0, 0) * p + G_axis.block<3, 1>(0, 3);
					sum += (a - b).squaredNorm(); n++;
				}
				if (n > 0) mat = sqrt(sum / n);
			}
			const int gt_edge = (GT_graph(y - 1, x - 1) > 0.0) ? 1 : 0;
			cout << "[SFS-338]\tCAND338\t" << ci->index_ << "\t" << y << "\t" << x
				<< "\t" << ci->score_ << "\t" << ci->inliner_
				<< "\t" << (ci->axis_raw_ * 180.0 / 3.14159265358979323846)
				<< "\t" << gt_edge << "\t" << rot << "\t" << mat << endl;
		}
		cout << "[SFS-338]\tCANDTOTAL\t" << LCS_out.size() << endl;
	}

	int count_move_state(0);

	cout << "#################### Incremental graph building ####################" << endl;
	//////#################### Incremental graph building ####################//
	if (LCS_out.empty() || CountTrue(shard_on_off) < 2) {
		cout << "SFS-NO-CANDIDATES no assembly state to save; exit 0" << endl;
		if (manifest_mode) {
			WriteStatus(manifest.output_dir, "no_state", N, CountTrue(shard_on_off), 0, 0.0,
				ElapsedSeconds(wall_start));
			const vector<int> cluster_id(N, -1);
			const vector<int> root_slot(N, -1);
			const vector<double> graph_score(N, 0.0);
			const vector<string> transform_file(N, "NONE");
			WriteClusters(manifest.output_dir, manifest.shards, shard_on_off, drop_reason,
				cluster_id, root_slot, graph_score, transform_file);
		}
		return 0;
	}
	const string manager_out_dir = manifest_mode ? EnsureTrailingSlash(manifest.output_dir) : (path + "Result");
	StateManager manager(state_topk, state_branch, shard, LCS_out, step_size, manager_out_dir);
	manager.BuildStep();
	if (manager.out_state_.empty()) {
		cout << "SFS-NO-CANDIDATES no assembly state to save; exit 0" << endl;
		if (manifest_mode) {
			WriteStatus(manifest.output_dir, "no_state", N, CountTrue(shard_on_off), 0, 0.0,
				ElapsedSeconds(wall_start));
			const vector<int> cluster_id(N, -1);
			const vector<int> root_slot(N, -1);
			const vector<double> graph_score(N, 0.0);
			const vector<string> transform_file(N, "NONE");
			WriteClusters(manifest.output_dir, manifest.shards, shard_on_off, drop_reason,
				cluster_id, root_slot, graph_score, transform_file);
		}
		return 0;
	}

	e_time = clock();
	double time_result = (e_time - s_time) / 1000;
	cout << "Time after data load : " << time_result << "sec" << endl;

	if (manager.out_state_.size() > 1) {
		if (manager.out_state_[0].state_score_ == manager.out_state_[1].state_score_)
			cout << "!!!!!!!!!! There is co-first ranked results check both results !!!!!!!!!!" << endl;
	}

	count_move_state = 0;
	iter = LCS_out.begin();
	vector<Trans> T_fine(N);
	vector<bool> right_sherd(N, true);
	for (int i = 0; i < N; i++) {
		if (!shard_on_off[i])
			right_sherd[i] = false;
	}

	// Straight-line equivalent of the space(1st)+f+s+g key sequence on state 0.
	// --- space (first_): reset right_sherd (count_move_state == 0 path) ---
	for (int i = 0; i < N; i++) {
		if (shard_on_off[i])
			right_sherd[i] = true;
		else
			right_sherd[i] = false;
	}

	// --- f (fine_): fine registration + CountResult + SaveAcc ---
	{
		cout << "#################### Performing Fine Registration ####################" << endl;
		int num_graph = manager.out_state_[count_move_state].graph_.size();
		vector<Trans> T_result = T_axis;
		vector<Matrix3d> R_fine(N);
		vector<Vector3d> t_fine(N);
		MatrixXd graph(N, N);
		for (int i = 0; i < N; i++) {
			T_fine[i].Set(Matrix4d::Identity());
			R_fine[i] = Matrix3d::Identity();
			t_fine[i] = { 0, 0, 0 };
			for (int j = 0; j < N; j++) {
				graph(i, j) = 0;
			}
		}

		// ########## Restore the solution
		for (int i = 0; i < num_graph; i++) {
			for (int j = 0; j < N; j++) {
				Matrix3d R_prev;
				Vector3d t_prev;
				if (manager.out_state_[count_move_state].graph_[i].node_[j]) {
					manager.out_state_[count_move_state].graph_[i].T_[j].Output(R_prev, t_prev);
					manager.shard_[j].Move(R_prev, t_prev, true);
					T_result[j].Input(R_prev, t_prev);
				}
			}
			for (int j = 0; j < N; j++) {
				if (manager.out_state_[count_move_state].graph_[i].node_[j]) {
					T_fine[j].Input(R_fine[j], t_fine[j]);
					T_result[j].Input(R_fine[j], t_fine[j]);
					Matrix3d R_dummy = Matrix3d::Identity();
					Vector3d t_dummy = { 0, double(200 * i), 0 };
					EdgeLineMove(manager.shard_[j].edge_line_, R_dummy, t_dummy);

					T_fine[j].Output(R_dummy, t_dummy);
					t_dummy[1] = t_dummy[1] + 200 * i;
				}
			}
		}
		string path_result = manifest_mode ? EnsureTrailingSlash(manifest.output_dir)
			: (path + "Result/");
		if (!manifest_mode || manifest.has_gt) {
			int k_sherd, k_edge, t_sherd, t_edge;
			tie(k_sherd, t_sherd, k_edge, t_edge)
				= CountResult(GT_graph, GT_trans,
					graph, T_result,
					right_sherd);

			pair<int, int> sherd_acc, edge_acc;
			sherd_acc = make_pair(k_sherd, t_sherd);
			edge_acc = make_pair(k_edge, t_edge);
			SaveAcc(path_result, sherd_acc, edge_acc, time_result);
		}
	}

	// --- s (save_): SaveResult ---
	{
		string path_result = manifest_mode ? EnsureTrailingSlash(manifest.output_dir)
			: (path + "Result/");
		SaveResult(pc_origin, manager, count_move_state, path_result);
		cout << "#################### Result save finish : " << path_result << endl;
	}

	// TICKET 335: measurement only -- how often the unchanged cuts fired. Printed only when a
	// switch is on, so the legacy path's output is unchanged.
	if (g_sfs_coverage || g_sfs_axis_sign_requested)
		cout << "[SFS-335] gates: baskets_erased_1.5=" << g_sfs_basket_erased_15
		<< " cands_erased_1.5=" << g_sfs_cand_erased_15
		<< " cands_erased_10=" << g_sfs_cand_erased_10
		<< " coverage=" << (g_sfs_coverage ? 1 : 0)
		<< " signed=" << (g_sfs_axis_sign ? 1 : 0) << endl;

	// TICKET 336: what the winning state is, before its matrices are written.
	if (g_sfs_stage_trace) {
		const State& out = manager.out_state_[count_move_state];
		cout << "[SFS-336]\tOUTSTATE\t" << count_move_state << "\t" << out.state_score_
			<< "\t" << out.graph_.size() << endl;
		for (size_t j = 0; j < out.graph_.size(); j++) {
			cout << "[SFS-336]\tCLUSTER\t" << j << "\t" << out.graph_[j].root_node_
				<< "\t" << out.graph_[j].graph_score_ << "\t";
			int first = 1;
			for (size_t k = 0; k < out.graph_[j].node_.size(); k++) {
				if (out.graph_[j].node_[k]) { cout << (first ? "" : ",") << (k + 1); first = 0; }
			}
			cout << endl;
		}
	}

	// --- g (ground_): save transformation matrices ---
	{
		string path_result = manifest_mode ? EnsureTrailingSlash(manifest.output_dir)
			: (path + "Result/");
		int num_graph = manager.out_state_[count_move_state].graph_.size();
		vector<int> cluster_id(N, -1);
		vector<int> root_slot(N, -1);
		vector<double> graph_score(N, 0.0);
		vector<string> transform_file(N, "NONE");
		for (int j = 0; j < num_graph; j++) {
			const RankingSubgraph& out_graph = manager.out_state_[count_move_state].graph_[j];
			for (int i = 0; i < N; i++) {
				if (out_graph.node_[i]) {
					cluster_id[i] = j;
					root_slot[i] = out_graph.root_node_ - 1;
					graph_score[i] = out_graph.graph_score_;
				}
			}
		}
		for (int i = 0; i < N; i++) {
			Matrix4d T_a, T_obj;
			Trans T_out;
			T_axis[i].Output(T_a);
			T_out.Set(T_a, i, i);
			for (int j = 0; j < num_graph; j++) {
				if (manager.out_state_[count_move_state].graph_[j].node_[i]) {
					manager.out_state_[count_move_state].graph_[j].T_[i].Output(T_obj);
					T_out.Input(T_obj);
					if (g_sfs_stage_trace) {
						cout << "[SFS-336]\tFINAL\t" << (i + 1) << "\t" << j;
						SfsTraceMat(T_out);
						cout << endl;
					}
					T_out.Save(path_result);
					transform_file[i] = "T_" + std::to_string(i) + "to_"
						+ std::to_string(i) + ".txt";
					break;
				}
			}
		}
		if (manifest_mode) {
			WriteStatus(manifest.output_dir, "ok", N, CountTrue(shard_on_off), num_graph,
				manager.out_state_[count_move_state].state_score_, ElapsedSeconds(wall_start));
			WriteClusters(manifest.output_dir, manifest.shards, shard_on_off, drop_reason,
				cluster_id, root_slot, graph_score, transform_file);
		}
		cout << "#################### Saving transformation matrix over : " << path_result << endl;
	}

	return 0;
}
