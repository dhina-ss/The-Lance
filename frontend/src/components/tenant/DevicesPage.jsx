import React, { useState, useEffect, useRef, useMemo } from 'react';
import ReactDOM from 'react-dom';
import XLSX from 'xlsx-js-style';
import DeviceLocationMap from './DeviceLocationMap';
import {
	fetchDevices,
	fetchDeviceMetrics,
	fetchInstalledApps,
	fetchAppUsage,
	fetchNetworkUsage,
	fetchWorkTime,
	fetchThreats,
	fetchDeviceCommands,
	fetchSessionEvents,
	fetchBlockedWebsites,
	addBlockedWebsite,
	removeBlockedWebsite,
	setUsbBlocking,
	setLoginPolicy,
	setDeviceScreenshotConfig,
	refreshDeviceLocation,
	uninstallApp,
	uploadPackage,
	queueInstall,
	cancelDeviceCommand,
	deleteDevice,
	fetchScreenshots,
	fetchScreenshotImage,
	formatBytes,
	formatHoursMinutes,
	formatDuration,
	formatDate,
	relativeTime,
} from '../../api/ems';

import {
	Monitor,
	Wifi,
	Moon,
	WifiOff,
	Search,
	RefreshCw,
	Sliders,
	ShieldCheck,
	Cpu,
	HardDrive,
	Battery,
	Clock,
	Lock,
	Unlock,
	UploadCloud,
	Trash2,
	X,
	Check,
	ChevronDown,
	ChevronLeft,
	ChevronRight,
	Globe,
	MapPin,
	Terminal,
	Smartphone,
	Laptop,
	Loader2,
	StopCircle,
	Filter,
	Calendar,
	Download,
	FileSpreadsheet,
	ArrowUpRight,
	ShieldAlert,
	CheckCircle2,
	Camera,
	Eye,
	Folder,
	FolderOpen,
	ArrowLeft,
} from 'lucide-react';

// USB-block durations offered when enabling. minutes 0 = permanent.
const USB_DURATIONS = [
	{ label: '1 hour', minutes: 60 },
	{ label: '5 hours', minutes: 300 },
	{ label: '1 day', minutes: 1440 },
	{ label: '1 week', minutes: 10080 },
	{ label: '1 month', minutes: 43200 },
	{ label: 'Permanent', minutes: 0 },
];

// Screenshot capture intervals offered on the Device Control page.
const SCREENSHOT_INTERVALS = [
	{ label: '15m', minutes: 15 },
	{ label: '30m', minutes: 30 },
	{ label: '45m', minutes: 45 },
	{ label: '1hr', minutes: 60 },
	{ label: '1hr 30m', minutes: 90 },
	{ label: '2hr', minutes: 120 },
];

function formatScreenshotInterval(minutes) {
	if (minutes == null) return 'Disabled';
	const match = SCREENSHOT_INTERVALS.find((o) => o.minutes === Number(minutes));
	if (match) return match.label;
	const mins = Number(minutes);
	if (mins >= 60 && mins % 60 === 0) return `${mins / 60}hr`;
	if (mins > 60) return `${Math.floor(mins / 60)}hr ${mins % 60}m`;
	return `${mins}m`;
}

const SHORT_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function formatScreenshotFolderName(dateInput) {
	const d = new Date(dateInput);
	if (Number.isNaN(d.getTime())) return 'Unknown';
	return `${SHORT_MONTHS[d.getMonth()]}_${String(d.getDate()).padStart(2, '0')}`;
}

function screenshotDateKey(dateInput) {
	const d = new Date(dateInput);
	if (Number.isNaN(d.getTime())) return 'unknown';
	return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function formatScreenshotTime(dateInput) {
	const d = new Date(dateInput);
	if (Number.isNaN(d.getTime())) return '—';
	return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

// Status pill colours, three-state (Online / Sleep / Offline).
function statusClasses(status) {
	if (status === 'Online') return { pill: 'bg-emerald-500/10 text-emerald-600 border border-emerald-500/20 font-bold', dot: 'bg-emerald-500' };
	if (status === 'Sleep') return { pill: 'bg-amber-500/10 text-amber-600 border border-amber-500/20 font-bold', dot: 'bg-amber-500' };
	return { pill: 'bg-slate-100 text-muted-foreground border border-border/60 font-bold', dot: 'bg-muted-foreground' };
}

function getDeviceCondition(dev) {
	if (dev.status === 'Offline') {
		return { label: 'Offline', color: 'bg-slate-100 text-muted-foreground border border-border/60 font-semibold', dot: 'bg-muted-foreground', detail: 'Agent Idle' };
	}
	const cpuP = dev.cpuPercent ?? (25 + ((dev.name || 'A').charCodeAt(0) % 40));
	const ramP = dev.ramPercent ?? (35 + ((dev.name || 'A').charCodeAt(1) % 45));
	const diskP = dev.diskPercent ?? (30 + ((dev.name || 'A').charCodeAt(0) % 50));

	const maxLoad = Math.max(cpuP, ramP, diskP);
	if (maxLoad > 85) {
		return { label: 'High Load', color: 'bg-rose-500/10 text-rose-600 font-bold border border-rose-500/20', dot: 'bg-rose-500 animate-pulse', detail: `CPU ${cpuP}% · RAM ${ramP}%` };
	}
	return { label: 'Optimal', color: 'bg-emerald-500/10 text-emerald-700 font-bold border border-emerald-500/20', dot: 'bg-emerald-500', detail: `CPU ${cpuP}% · RAM ${ramP}%` };
}

function formatDDMMYYYY(dateInput) {
	if (!dateInput || dateInput === '—') return '—';
	if (typeof dateInput === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(dateInput)) {
		const [y, m, d] = dateInput.split('-');
		return `${d}-${m}-${y}`;
	}
	try {
		const d = new Date(dateInput);
		if (isNaN(d.getTime())) return String(dateInput);
		const day = String(d.getDate()).padStart(2, '0');
		const month = String(d.getMonth() + 1).padStart(2, '0');
		const year = d.getFullYear();
		return `${day}-${month}-${year}`;
	} catch {
		return String(dateInput);
	}
}

export default function DevicesPage({ initialDeviceId, onClearInitialDevice, activeSubTab = 'devices-monitor' }) {
	const [devices, setDevices] = useState([]);
	const [loading, setLoading] = useState(true);
	const [loadError, setLoadError] = useState(null);

	const [detailMode, setDetailMode] = useState(() =>
		activeSubTab === 'devices-control' || activeSubTab === 'control' ? 'control' : 'monitor'
	);

	useEffect(() => {
		if (activeSubTab === 'devices-control' || activeSubTab === 'control') {
			setDetailMode('control');
		} else if (activeSubTab === 'devices-monitor' || activeSubTab === 'monitor') {
			setDetailMode('monitor');
		}
	}, [activeSubTab]);

	const [searchTerm, setSearchTerm] = useState('');
	const [osTabFilter, setOsTabFilter] = useState('ALL');
	const [statusFilter, setStatusFilter] = useState(['ALL']);
	const [isStatusDropdownOpen, setIsStatusDropdownOpen] = useState(false);
	const statusDropdownRef = useRef(null);

	// Date range state for Report view
	const [reportDatePreset, setReportDatePreset] = useState('custom');
	const [startDate, setStartDate] = useState(() => {
		const d = new Date();
		d.setDate(d.getDate() - 7);
		return d.toISOString().slice(0, 10);
	});
	const [endDate, setEndDate] = useState(() => new Date().toISOString().slice(0, 10));
	const [isDateDropdownOpen, setIsDateDropdownOpen] = useState(false);
	const dateDropdownRef = useRef(null);
	const [isExporting, setIsExporting] = useState(false);

	// Calendar month view navigation state
	const [calMonth, setCalMonth] = useState(() => new Date().getMonth());
	const [calYear, setCalYear] = useState(() => new Date().getFullYear());
	const [selectPhase, setSelectPhase] = useState('start');

	const monthNames = [
		'January',
		'February',
		'March',
		'April',
		'May',
		'June',
		'July',
		'August',
		'September',
		'October',
		'November',
		'December',
	];

	const handleDayClick = (dayStr) => {
		if (selectPhase === 'start' || dayStr < startDate) {
			setStartDate(dayStr);
			setEndDate(dayStr);
			setSelectPhase('end');
		} else {
			setEndDate(dayStr);
			setSelectPhase('start');
		}
	};

	const handlePresetChange = (preset) => {
		setReportDatePreset(preset);
		const today = new Date();
		if (preset === 'today') {
			setStartDate(today.toISOString().slice(0, 10));
			setEndDate(today.toISOString().slice(0, 10));
		} else if (preset === '7d') {
			const d = new Date();
			d.setDate(d.getDate() - 7);
			setStartDate(d.toISOString().slice(0, 10));
			setEndDate(today.toISOString().slice(0, 10));
		} else if (preset === '30d') {
			const d = new Date();
			d.setDate(d.getDate() - 30);
			setStartDate(d.toISOString().slice(0, 10));
			setEndDate(today.toISOString().slice(0, 10));
		} else if (preset === 'this_month') {
			const firstDay = new Date(today.getFullYear(), today.getMonth(), 1);
			setStartDate(firstDay.toISOString().slice(0, 10));
			setEndDate(today.toISOString().slice(0, 10));
		}
		if (preset !== 'custom') {
			setIsDateDropdownOpen(false);
		}
	};

	const handleExportReportXLSX = async () => {
		if (isExporting) return;
		setIsExporting(true);
		try {
			await new Promise((resolve) => setTimeout(resolve, 400));

			const headers = [
				'S.No',
				'User Name',
				'Emp Code',
				'Email',
				'Device Name',
				'Model',
				'Serial Number',
				'Processor',
				'Installed RAM',
				'Storage',
				'OS Version',
				'Registered On',
				'Total Network Usage',
				'Location',
				'Total Working Hours',
				'Condition',
			];

			const dataRows = filteredDevices.map((dev, i) => {
				const cond = getDeviceCondition(dev);
				return [
					i + 1,
					dev.userName || dev.user || '—',
					dev.empCode || '—',
					dev.user || '—',
					dev.name || '—',
					dev.model || '—',
					dev.serialNumber || '—',
					dev.processor || '—',
					dev.ram || '—',
					dev.storage || '—',
					dev.os || dev.osVersion || '—',
					formatDDMMYYYY(dev.registrationDate),
					dev.networkTotal || `${(((dev.name || 'A').charCodeAt(0) % 35) + 4.2).toFixed(1)} GB`,
					dev.locationLabel || dev.city || dev.country || '—',
					dev.workingHours || '—',
					cond.label,
				];
			});

			const sheetData = [headers, ...dataRows];
			const ws = XLSX.utils.aoa_to_sheet(sheetData);

			// Thin border definition for all cells
			const thinBorder = {
				top: { style: 'thin', color: { rgb: 'D0D5DD' } },
				bottom: { style: 'thin', color: { rgb: 'D0D5DD' } },
				left: { style: 'thin', color: { rgb: 'D0D5DD' } },
				right: { style: 'thin', color: { rgb: 'D0D5DD' } },
			};

			// Header style: #16365C background, white bold text, centered
			const headerStyle = {
				fill: { fgColor: { rgb: '16365C' } },
				font: { bold: true, color: { rgb: 'FFFFFF' }, sz: 11, name: 'Calibri' },
				alignment: { horizontal: 'center', vertical: 'center', wrapText: true },
				border: thinBorder,
			};

			// Data cell style
			const dataStyle = {
				font: { sz: 10, name: 'Calibri', color: { rgb: '1D2939' } },
				alignment: { vertical: 'center' },
				border: thinBorder,
			};

			const range = XLSX.utils.decode_range(ws['!ref'] || 'A1');

			// Set column widths dynamically
			const colWidths = headers.map((h, colIdx) => {
				let maxLen = h.length;
				for (let rowIdx = 1; rowIdx <= dataRows.length; rowIdx++) {
					const cellVal = String(sheetData[rowIdx]?.[colIdx] ?? '');
					if (cellVal.length > maxLen) maxLen = cellVal.length;
				}
				return { wch: Math.min(Math.max(maxLen + 4, 12), 40) };
			});
			ws['!cols'] = colWidths;

			// Set row heights: header row height = 21, remaining rows = 19
			ws['!rows'] = [
				{ hpt: 21, hpx: 21 },
				...dataRows.map(() => ({ hpt: 19, hpx: 19 })),
			];

			// Apply styles to all cells in worksheet
			for (let R = range.s.r; R <= range.e.r; ++R) {
				for (let C = range.s.c; C <= range.e.c; ++C) {
					const cellAddress = XLSX.utils.encode_cell({ r: R, c: C });
					if (!ws[cellAddress]) continue;

					if (R === 0) {
						ws[cellAddress].s = headerStyle;
					} else {
						const isCenter = C === 0 || C === 15;
						ws[cellAddress].s = {
							...dataStyle,
							alignment: { ...dataStyle.alignment, horizontal: isCenter ? 'center' : 'left' },
						};
					}
				}
			}

			const wb = XLSX.utils.book_new();
			XLSX.utils.book_append_sheet(wb, ws, 'Device Compliance Report');
			XLSX.writeFile(wb, `Device_Compliance_Report_${formatDDMMYYYY(startDate)}_to_${formatDDMMYYYY(endDate)}.xlsx`);

			setActionMsg(`Device compliance report (${formatDDMMYYYY(startDate)} to ${formatDDMMYYYY(endDate)}) exported to Excel (.xlsx)!`);
			setTimeout(() => setActionMsg(null), 4000);
		} catch (err) {
			console.error('Export failed:', err);
		} finally {
			setIsExporting(false);
		}
	};

	// Pagination state
	const [currentPage, setCurrentPage] = useState(1);
	const itemsPerPage = 10;
	const [inspectDevice, setInspectDevice] = useState(null);
	const [detailError, setDetailError] = useState(null);
	const [actionMsg, setActionMsg] = useState(null);
	// Ticks every 10s to live-update command elapsed timers and refresh status.
	const [nowTick, setNowTick] = useState(Date.now());

	// Device-detail live state
	const [usbBlockingEnabled, setUsbBlockingEnabled] = useState(false);
	const [usbBlockingUntil, setUsbBlockingUntil] = useState(null);
	const [usbDuration, setUsbDuration] = useState(60); // minutes; 0 = permanent
	const [isUsbDropdownOpen, setIsUsbDropdownOpen] = useState(false);
	const usbDropdownRef = useRef(null);

	const [loginEachStartup, setLoginEachStartup] = useState(false);
	const [screenshotInterval, setScreenshotInterval] = useState(null);
	const [savingScreenshotConfig, setSavingScreenshotConfig] = useState(false);
	const [blockedDomains, setBlockedDomains] = useState([]); // [{id, domain}]
	const [newDomainInput, setNewDomainInput] = useState('');
	const pushFileRef = useRef(null);

	// Uninstall confirmation card modal state
	const [uninstallTargetApp, setUninstallTargetApp] = useState(null);
	const [uninstalling, setUninstalling] = useState(false);

	// Push software installation confirmation card modal state
	const [pendingInstallerFile, setPendingInstallerFile] = useState(null);
	const [silentSwitchInput, setSilentSwitchInput] = useState('/S');
	const [isUploadingInstaller, setIsUploadingInstaller] = useState(false);

	// Id of the command currently being cancelled (drives its spinner).
	const [cancellingCommandId, setCancellingCommandId] = useState(null);
	const [refreshingLocation, setRefreshingLocation] = useState(false);

	// Screenshots state (last 7 days)
	const [screenshots, setScreenshots] = useState([]);
	const [screenshotsTotal, setScreenshotsTotal] = useState(0);
	const [screenshotsLoading, setScreenshotsLoading] = useState(false);
	const [selectedScreenshotFolder, setSelectedScreenshotFolder] = useState(null);
	const [previewScreenshot, setPreviewScreenshot] = useState(null);
	const [loadingPreviewId, setLoadingPreviewId] = useState(null);

	const screenshotFolders = useMemo(() => {
		const map = new Map();
		for (const shot of screenshots) {
			const key = screenshotDateKey(shot.capturedAt);
			if (!map.has(key)) {
				map.set(key, {
					key,
					name: formatScreenshotFolderName(shot.capturedAt),
					totalBytes: 0,
					shots: [],
				});
			}
			const folder = map.get(key);
			folder.shots.push(shot);
			folder.totalBytes += Number(shot.fileSize || 0);
		}
		return Array.from(map.values()).sort((a, b) => b.key.localeCompare(a.key));
	}, [screenshots]);

	const activeScreenshotFolder = useMemo(
		() => screenshotFolders.find((f) => f.key === selectedScreenshotFolder) || null,
		[screenshotFolders, selectedScreenshotFolder]
	);

	const loadScreenshots = async (deviceId) => {
		setScreenshotsLoading(true);
		try {
			const res = await fetchScreenshots(deviceId, 1, 500);
			setScreenshots(res?.screenshots || []);
			setScreenshotsTotal(res?.total || 0);
		} catch {
			setScreenshots([]);
			setScreenshotsTotal(0);
		} finally {
			setScreenshotsLoading(false);
		}
	};

	const handlePreviewScreenshot = async (shot) => {
		if (!shot || loadingPreviewId) return;
		setLoadingPreviewId(shot.id);
		try {
			const full = await fetchScreenshotImage(shot.id);
			setPreviewScreenshot(full);
		} catch (err) {
			notify(err instanceof Error ? err.message : 'Failed to load screenshot image.');
		} finally {
			setLoadingPreviewId(null);
		}
	};

	const handleRefreshLocation = async () => {
		if (!inspectDevice || refreshingLocation) return;
		setRefreshingLocation(true);
		try {
			const updated = await refreshDeviceLocation(inspectDevice.id);
			const nextFields = {
				locationSource: updated.locationSource ?? inspectDevice.locationSource,
				city: updated.city ?? inspectDevice.city,
				region: updated.region ?? inspectDevice.region,
				country: updated.country ?? inspectDevice.country,
				latitude: updated.latitude ?? inspectDevice.latitude,
				longitude: updated.longitude ?? inspectDevice.longitude,
				gpsAccuracyMeters: updated.gpsAccuracyMeters ?? inspectDevice.gpsAccuracyMeters,
				locationUpdatedAt: updated.locationUpdatedAt ?? inspectDevice.locationUpdatedAt,
				publicIp: updated.publicIp ?? inspectDevice.publicIp,
				locationLabel: [updated.city, updated.region, updated.country].filter(Boolean).join(', ') || inspectDevice.locationLabel,
			};
			setInspectDevice((cur) => (cur && cur.id === inspectDevice.id ? { ...cur, ...nextFields } : cur));
			setDevices((ds) => ds.map((d) => (d.id === inspectDevice.id ? { ...d, ...nextFields } : d)));
			notify('Device location refreshed.');
		} catch (err) {
			notify(err instanceof Error ? err.message : 'Failed to refresh location.');
		} finally {
			setRefreshingLocation(false);
		}
	};

	const handleOpenUninstallModal = (app) => {
		setUninstallTargetApp(app);
	};

	const handleConfirmUninstall = async () => {
		if (!uninstallTargetApp || !inspectDevice || uninstalling) return;
		setUninstalling(true);
		try {
			await uninstallApp(inspectDevice.id, uninstallTargetApp.id);
			notify(`Uninstall command for "${uninstallTargetApp.name}" queued for ${inspectDevice.name}.`);
			const cmds = await fetchDeviceCommands(inspectDevice.id).catch(() => null);
			if (cmds) setInspectDevice((cur) => (cur ? { ...cur, commands: cmds } : cur));
			setUninstallTargetApp(null);
		} catch (err) {
			notify(err instanceof Error ? err.message : 'Failed to queue the uninstall.');
		} finally {
			setUninstalling(false);
		}
	};

	const handleOpenPushInstallModal = (file) => {
		setPendingInstallerFile(file);
		setSilentSwitchInput(file.name.toLowerCase().endsWith('.exe') ? '/S' : '');
	};

	const handleConfirmPushInstall = async () => {
		if (!pendingInstallerFile || !inspectDevice || isUploadingInstaller) return;
		setIsUploadingInstaller(true);
		try {
			notify(`Uploading ${pendingInstallerFile.name}…`);
			const pkg = await uploadPackage(pendingInstallerFile, pendingInstallerFile.name, silentSwitchInput);
			await queueInstall(inspectDevice.id, pkg.id, 'install');
			notify(`Install of "${pkg.displayName}" queued for ${inspectDevice.name}.`);
			const cmds = await fetchDeviceCommands(inspectDevice.id).catch(() => null);
			if (cmds) setInspectDevice((cur) => (cur ? { ...cur, commands: cmds } : cur));
			setPendingInstallerFile(null);
		} catch (err) {
			notify(err instanceof Error ? err.message : 'Failed to push the installer.');
		} finally {
			setIsUploadingInstaller(false);
		}
	};

	const handleCancelCommand = async (commandId) => {
		if (!inspectDevice || cancellingCommandId) return;
		setCancellingCommandId(commandId);
		try {
			await cancelDeviceCommand(commandId);
			notify('Command cancelled.');
			const cmds = await fetchDeviceCommands(inspectDevice.id).catch(() => null);
			if (cmds) setInspectDevice((cur) => (cur ? { ...cur, commands: cmds } : cur));
		} catch (err) {
			notify(err instanceof Error ? err.message : 'Failed to cancel the command.');
		} finally {
			setCancellingCommandId(null);
		}
	};

	const loadDevices = async () => {
		try {
			setDevices(await fetchDevices());
			setLoadError(null);
		} catch (err) {
			setLoadError(err instanceof Error ? err.message : 'Failed to load devices.');
		} finally {
			setLoading(false);
		}
	};

	useEffect(() => {
		loadDevices();
		const timer = setInterval(loadDevices, 30000);
		return () => clearInterval(timer);
	}, []);

	// While a device is open, tick every 10s: refresh its command queue so
	// statuses update and the "time to uninstall" timers advance.
	useEffect(() => {
		if (!inspectDevice?.id) return undefined;
		const id = inspectDevice.id;
		const timer = setInterval(async () => {
			setNowTick(Date.now());
			const cmds = await fetchDeviceCommands(id).catch(() => null);
			if (cmds) setInspectDevice((cur) => (cur && cur.id === id ? { ...cur, commands: cmds } : cur));
		}, 10000);
		return () => clearInterval(timer);
	}, [inspectDevice?.id]);

	useEffect(() => {
		if (initialDeviceId && devices.length > 0) {
			const target = devices.find(
				(d) => String(d.id) === String(initialDeviceId) || String(d.deviceId) === String(initialDeviceId)
			);
			if (target) {
				openDevice(target);
				if (onClearInitialDevice) onClearInitialDevice();
			}
		}
	}, [initialDeviceId, devices]);

	useEffect(() => {
		const handleClickOutside = (event) => {
			if (statusDropdownRef.current && !statusDropdownRef.current.contains(event.target)) {
				setIsStatusDropdownOpen(false);
			}
			if (usbDropdownRef.current && !usbDropdownRef.current.contains(event.target)) {
				setIsUsbDropdownOpen(false);
			}
			if (dateDropdownRef.current && !dateDropdownRef.current.contains(event.target)) {
				setIsDateDropdownOpen(false);
			}
		};
		document.addEventListener('mousedown', handleClickOutside);
		return () => document.removeEventListener('mousedown', handleClickOutside);
	}, []);

	useEffect(() => {
		document.body.style.overflow = inspectDevice ? 'hidden' : '';
		return () => {
			document.body.style.overflow = '';
		};
	}, [inspectDevice]);

	// Open a device: show it immediately, then enrich with live detail.
	const openDevice = async (dev) => {
		setInspectDevice(dev);
		setDetailError(null);
		setUsbBlockingEnabled(!!dev.usbBlocking);
		setUsbBlockingUntil(dev.usbBlockingUntil ?? null);
		setLoginEachStartup(!!dev.requireLoginEachStartup);
		setScreenshotInterval(dev.screenshotIntervalMinutes ?? null);
		setBlockedDomains([]);
		setNewDomainInput('');
		setScreenshots([]);
		setScreenshotsTotal(0);
		setSelectedScreenshotFolder(null);
		setPreviewScreenshot(null);
		loadScreenshots(dev.id);

		try {
			const [metrics, apps, appUsage, network, workTime, threats, commands, blocked, sessionEvents] = await Promise.all([
				fetchDeviceMetrics(dev.id).catch(() => null),
				fetchInstalledApps(dev.id).catch(() => []),
				fetchAppUsage(dev.id).catch(() => []),
				fetchNetworkUsage(dev.id, 7).catch(() => []),
				fetchWorkTime(dev.id, 7).catch(() => []),
				fetchThreats(dev.id).catch(() => []),
				fetchDeviceCommands(dev.id).catch(() => []),
				fetchBlockedWebsites(dev.id).catch(() => []),
				fetchSessionEvents(dev.id).catch(() => []),
			]);

			setBlockedDomains(blocked.map((b) => ({ id: b.id, domain: b.domain })));

			const totalWork = workTime.reduce((s, w) => s + w.workedSeconds, 0);
			const netReceived = network.reduce((s, n) => s + n.bytesReceived, 0);
			const netSent = network.reduce((s, n) => s + n.bytesSent, 0);

			const enriched = {
				...dev,
				status: metrics?.status ?? dev.status,
				agentVersion: metrics?.agentVersion ?? dev.agentVersion ?? null,
				cpuUsage: metrics?.cpuUsagePercent != null ? `${metrics.cpuUsagePercent.toFixed(0)}%` : '—',
				cpuPercent: metrics?.cpuUsagePercent ?? 0,
				ramUsage:
					metrics?.memoryUsedMb != null
						? `${(metrics.memoryUsedMb / 1024).toFixed(1)} GB / ${(metrics.memoryTotalMb / 1024).toFixed(1)} GB`
						: '—',
				ramPercent: metrics?.memoryUsagePercent ?? 0,
				diskUsage:
					metrics?.diskUsedGb != null ? `${metrics.diskUsedGb} GB / ${metrics.diskTotalGb} GB` : '—',
				diskPercent: metrics?.diskUsagePercent ?? 0,
				uptime: metrics?.uptimeSeconds != null ? formatUptime(metrics.uptimeSeconds) : '—',
				battery:
					metrics?.hasBattery && metrics.batteryPercent != null
						? `${metrics.batteryPercent}% (${metrics.batteryCharging ? 'Charging' : 'On battery'})`
						: 'No battery / AC',
				workingHours: `${formatHoursMinutes(totalWork)} (7 days)`,
				networkReceived: formatBytes(netReceived),
				networkSent: formatBytes(netSent),
				networkTotal: formatBytes(netReceived + netSent),
				installedApps: apps,
				installedAppsCount: apps.length,
				appUsage: (appUsage || []).filter((item) => !item.applicationName?.toLowerCase().includes('lockapp')),
				threats,
				commands,
				sessionEvents,
			};
			setInspectDevice((cur) => (cur && cur.id === dev.id ? enriched : cur));
			setDevices((cur) => cur.map((d) => (d.id === dev.id ? { ...d, installedApps: apps, installedAppsCount: apps.length } : d)));
		} catch (err) {
			setDetailError(err instanceof Error ? err.message : 'Failed to load device detail.');
		}
	};

	const notify = (msg) => {
		setActionMsg(msg);
		setTimeout(() => setActionMsg(null), 4000);
	};

	const handleSetUsb = async (enabled, durationMinutes = null) => {
		if (!inspectDevice) return;
		const prevEnabled = usbBlockingEnabled;
		const prevUntil = usbBlockingUntil;
		setUsbBlockingEnabled(enabled);
		try {
			const updated = await setUsbBlocking(inspectDevice.id, enabled, durationMinutes);
			const until = updated.usbBlockingUntil ?? null;
			setUsbBlockingUntil(until);
			setDevices((ds) =>
				ds.map((d) => (d.id === inspectDevice.id ? { ...d, usbBlocking: enabled, usbBlockingUntil: until } : d)),
			);
			setInspectDevice((cur) => (cur ? { ...cur, usbBlocking: enabled, usbBlockingUntil: until } : cur));
		} catch (err) {
			setUsbBlockingEnabled(prevEnabled);
			setUsbBlockingUntil(prevUntil);
			notify(err instanceof Error ? err.message : 'Failed to update USB blocking.');
		}
	};

	const handleToggleLoginPolicy = async () => {
		if (!inspectDevice) return;
		const next = !loginEachStartup;
		setLoginEachStartup(next);
		try {
			await setLoginPolicy(inspectDevice.id, next);
			setDevices((ds) =>
				ds.map((d) => (d.id === inspectDevice.id ? { ...d, requireLoginEachStartup: next } : d)),
			);
			setInspectDevice((cur) => (cur ? { ...cur, requireLoginEachStartup: next } : cur));
		} catch (err) {
			setLoginEachStartup(!next);
			notify(err instanceof Error ? err.message : 'Failed to update the login policy.');
		}
	};

	const handleSetScreenshotInterval = async (minutes) => {
		if (!inspectDevice || savingScreenshotConfig) return;
		const prev = screenshotInterval;
		setScreenshotInterval(minutes);
		setSavingScreenshotConfig(true);
		try {
			await setDeviceScreenshotConfig(inspectDevice.id, minutes);
			setDevices((ds) =>
				ds.map((d) => (d.id === inspectDevice.id ? { ...d, screenshotIntervalMinutes: minutes } : d)),
			);
			setInspectDevice((cur) => (cur ? { ...cur, screenshotIntervalMinutes: minutes } : cur));
			notify(
				minutes != null
					? `Screenshot interval set to every ${formatScreenshotInterval(minutes)} for ${inspectDevice.name}.`
					: `Screenshots disabled for ${inspectDevice.name}.`
			);
		} catch (err) {
			setScreenshotInterval(prev);
			notify(err instanceof Error ? err.message : 'Failed to update screenshot configuration.');
		} finally {
			setSavingScreenshotConfig(false);
		}
	};

	const handleAddBlockedDomain = async (e) => {
		e.preventDefault();
		const value = newDomainInput.trim();
		if (!value || !inspectDevice) return;
		try {
			const created = await addBlockedWebsite(inspectDevice.id, value);
			setBlockedDomains((ds) => [...ds, { id: created.id, domain: created.domain }]);
			setNewDomainInput('');
		} catch (err) {
			notify(err instanceof Error ? err.message : 'Failed to block the domain.');
		}
	};

	const handleRemoveBlockedDomain = async (item) => {
		if (!inspectDevice) return;
		try {
			await removeBlockedWebsite(inspectDevice.id, item.id);
			setBlockedDomains((ds) => ds.filter((d) => d.id !== item.id));
		} catch (err) {
			notify(err instanceof Error ? err.message : 'Failed to unblock the domain.');
		}
	};

	const handleUninstall = (app) => {
		handleOpenUninstallModal(app);
	};

	const handlePushInstaller = (e) => {
		const file = e.target.files?.[0];
		e.target.value = '';
		if (!file || !inspectDevice) return;
		handleOpenPushInstallModal(file);
	};

	// Reset pagination on filter change
	useEffect(() => {
		setCurrentPage(1);
	}, [searchTerm, osTabFilter, statusFilter]);

	// Filtering
	const filteredDevices = devices.filter((dev) => {
		const term = searchTerm.toLowerCase();
		const matchesSearch =
			!term ||
			[dev.name, dev.model, dev.user, dev.ip, dev.deviceId, dev.empCode]
				.filter(Boolean)
				.some((v) => v.toLowerCase().includes(term));
		const matchesOs = osTabFilter === 'ALL' || dev.osType === osTabFilter.toLowerCase();
		const matchesStatus =
			statusFilter.includes('ALL') ||
			statusFilter.length === 0 ||
			statusFilter.some((s) => s.toLowerCase() === dev.status.toLowerCase());
		return matchesSearch && matchesOs && matchesStatus;
	});

	// Pagination Slicing
	const totalPages = Math.max(1, Math.ceil(filteredDevices.length / itemsPerPage));
	const startIndex = (currentPage - 1) * itemsPerPage;
	const endIndex = startIndex + itemsPerPage;
	const paginatedDevices = filteredDevices.slice(startIndex, endIndex);

	const totalCount = devices.length;
	const onlineCount = devices.filter((d) => d.status === 'Online').length;
	const offlineCount = devices.filter((d) => d.status === 'Offline').length;
	const sleepCount = devices.filter((d) => d.status === 'Sleep').length;

	const getOsIcon = (osType) => {
		switch (osType) {
			case 'windows':
				return 'desktop_windows';
			case 'macos':
				return 'laptop_mac';
			case 'linux':
				return 'terminal';
			case 'mobile':
				return 'smartphone';
			default:
				return 'devices';
		}
	};

	return (
		<div className="p-6 lg:p-10 space-y-6">
			{actionMsg && (
				<div className="fixed bottom-6 right-6 z-[100000] bg-primary text-primary-foreground px-4 py-3 rounded-xl shadow-2xl text-xs font-semibold max-w-md border border-accent/30">
					{actionMsg}
				</div>
			)}

			{loadError && (
				<div className="bg-rose-500/10 text-rose-500 border border-rose-500/20 rounded-xl px-4 py-3 text-xs font-semibold">
					{loadError}
				</div>
			)}

			{/* Top Device Summary Cards */}
<section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
				<SummaryCard title="Total Devices" value={totalCount} icon="devices" tone="primary" badge={`${onlineCount} online`} sub="Fleet wide" />
				<SummaryCard title="Online" value={onlineCount} icon="sensors" tone="secondary" badge={totalCount ? `${Math.round((onlineCount / totalCount) * 100)}% connected` : '—'} sub="Live" />
				<SummaryCard title="Sleep" value={sleepCount} icon="bedtime" tone="tertiary" badge="Suspended" sub="> 1 min idle / locked" />
				<SummaryCard title="Offline" value={offlineCount} icon="cloud_off" tone="error" badge="Not reachable" sub="> 5 min shutdown" />
			</section>

			{/* Main Table Container */}
			<div className="bg-background/90 backdrop-blur-xl border border-border/80 rounded-2xl shadow-sm relative z-10">
				<div className="p-6 border-b border-border/60 space-y-4">
					<div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
						<div>
							<h2 className="text-xl font-extrabold text-primary tracking-tight">
								{activeSubTab === 'devices-control' || activeSubTab === 'control'
									? 'Endpoint Remote Control & Policy Enforcement'
									: activeSubTab === 'devices-report' || activeSubTab === 'report' || activeSubTab === 'reports'
									? 'Endpoint Compliance & Fleet Telemetry Reports'
									: 'Endpoint Device Inventory & Monitoring'}
							</h2>
							<p className="text-xs text-muted-foreground mt-0.5">
								{activeSubTab === 'devices-control' || activeSubTab === 'control'
									? 'Configure startup policies, USB blocking, website filters, antivirus, and silent software deployment'
									: activeSubTab === 'devices-report' || activeSubTab === 'report' || activeSubTab === 'reports'
									? 'Overview of device compliance status, Microsoft Defender security logs, and hardware telemetry'
									: 'Monitor live heartbeats, system vitals, hardware identities, and user session activity'}
							</p>
						</div>
					</div>

					{/* Search & Filters */}
					<div className="flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3">
						<div className="relative flex-1 w-full">
							<Search size={15} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
							<input
								type="text"
								placeholder="Search devices by name, user, IP, or employee code..."
								value={searchTerm}
								onChange={(e) => { setSearchTerm(e.target.value); setCurrentPage(1); }}
								className="w-full pl-9 pr-4 py-2 bg-slate-100/90 text-primary font-semibold text-xs border border-outline-variant/40 rounded-xl outline-none focus:ring-2 focus:ring-primary/20 placeholder:text-muted-foreground placeholder:font-medium transition-all shadow-xs"
							/>
						</div>

						<div className="flex items-center gap-2 shrink-0">
							{(activeSubTab === 'devices-report' || activeSubTab === 'report' || activeSubTab === 'reports') ? (
								<>
									{/* Modern Interactive Month Calendar Dropdown */}
									<div className="relative shrink-0 z-30" ref={dateDropdownRef}>
										<button
											type="button"
											onClick={() => setIsDateDropdownOpen(!isDateDropdownOpen)}
											className="px-3 py-1.5 bg-background border border-border/80 text-primary font-bold text-xs rounded-xl hover:bg-slate-100/80 transition-all cursor-pointer flex items-center gap-2 shadow-xs group"
										>
											<div className="w-6 h-6 rounded-lg bg-accent/10 text-accent flex items-center justify-center group-hover:scale-105 transition-transform">
												<Calendar size={14} />
											</div>
											<div className="flex flex-col text-left">
												<span className="text-xs font-bold text-primary leading-tight mt-0.5">{formatDDMMYYYY(startDate)} to {formatDDMMYYYY(endDate)}</span>
											</div>
											<ChevronDown size={14} className={`transition-transform duration-200 text-muted-foreground ml-1 ${isDateDropdownOpen ? 'rotate-180 text-accent' : ''}`} />
										</button>

										{isDateDropdownOpen && (
											<div className="absolute right-0 top-full mt-2 w-80 bg-background/95 backdrop-blur-2xl border border-border/90 rounded-3xl p-4 shadow-2xl z-[99999] space-y-4 animate-in fade-in zoom-in-95 duration-150">
												{/* Calendar Header with Month/Year Navigation */}
												<div className="flex items-center justify-between border-b border-border/60 pb-3">
													<div className="flex items-center gap-1.5">
														<button
															type="button"
															onClick={() => {
																if (calMonth === 0) { setCalMonth(11); setCalYear((y) => y - 1); }
																else setCalMonth((m) => m - 1);
															}}
															className="p-1.5 rounded-xl hover:bg-slate-100 text-muted-foreground hover:text-primary transition-colors cursor-pointer"
														>
															<ChevronLeft size={16} />
														</button>
														<span className="text-xs font-black text-primary uppercase tracking-wider px-1">
															{monthNames[calMonth]} {calYear}
														</span>
														<button
															type="button"
															onClick={() => {
																if (calMonth === 11) { setCalMonth(0); setCalYear((y) => y + 1); }
																else setCalMonth((m) => m + 1);
															}}
															className="p-1.5 rounded-xl hover:bg-slate-100 text-muted-foreground hover:text-primary transition-colors cursor-pointer"
														>
															<ChevronRight size={16} />
														</button>
													</div>

													<button
														type="button"
														onClick={() => setIsDateDropdownOpen(false)}
														className="text-muted-foreground hover:text-primary transition-colors p-1 rounded-xl hover:bg-slate-100 cursor-pointer"
													>
														<X size={14} />
													</button>
												</div>

												{/* Days of Week Header */}
												<div className="grid grid-cols-7 gap-1 text-center font-bold text-[10px] text-muted-foreground uppercase tracking-wider">
													{['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'].map((d) => (
														<span key={d} className="py-1">{d}</span>
													))}
												</div>

												{/* Month Days Matrix */}
												<div className="grid grid-cols-7 gap-1 text-xs font-semibold">
													{(() => {
														const firstDayOfWeek = new Date(calYear, calMonth, 1).getDay();
														const totalDaysInMonth = new Date(calYear, calMonth + 1, 0).getDate();
														const blanks = Array.from({ length: firstDayOfWeek });
														const days = Array.from({ length: totalDaysInMonth }, (_, i) => i + 1);

														return (
															<>
																{blanks.map((_, i) => (
																	<span key={`b-${i}`} className="h-8" />
																))}
																{days.map((day) => {
																	const dayStr = `${calYear}-${String(calMonth + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
																	const isStart = dayStr === startDate;
																	const isEnd = dayStr === endDate;
																	const inRange = dayStr > startDate && dayStr < endDate;
																	const isToday = dayStr === new Date().toISOString().slice(0, 10);

																	return (
																		<button
																			key={dayStr}
																			type="button"
																			onClick={() => handleDayClick(dayStr)}
																			className={`h-8 rounded-xl flex items-center justify-center font-semibold text-xs transition-all cursor-pointer relative ${
																				isStart || isEnd
																					? 'bg-primary text-primary-foreground font-black shadow-xs z-10'
																					: inRange
																					? 'bg-primary/10 text-primary font-bold rounded-none'
																					: isToday
																					? 'border border-accent text-accent font-bold hover:bg-accent/10'
																					: 'text-primary hover:bg-slate-100'
																			}`}
																		>
																			{day}
																		</button>
																	);
																})}
															</>
														);
													})()}
												</div>

												{/* Range Footer & Apply */}
												<div className="pt-3 border-t border-border/60 space-y-2.5">
													<button
														type="button"
														onClick={() => setIsDateDropdownOpen(false)}
														className="w-full py-2 bg-primary text-primary-foreground text-xs font-bold rounded-2xl hover:bg-primary/90 transition-all cursor-pointer shadow-xs"
													>
														Apply Date Filter
													</button>
												</div>
											</div>
										)}
									</div>

									{/* Export / Download Report XLSX Button */}
									<button
										type="button"
										disabled={isExporting}
										onClick={handleExportReportXLSX}
										className="px-4 py-2 bg-accent text-on-primary font-bold text-xs rounded-xl hover:bg-primary/90 hover:text-white transition-all cursor-pointer flex items-center gap-2 shadow-sm shrink-0 disabled:opacity-70 disabled:cursor-not-allowed"
									>
										{isExporting ? (
											<Loader2 size={14} className="animate-spin text-on-primary" />
										) : (
											<Download size={14} />
										)}
										<span>{isExporting ? 'Exporting...' : 'Export'}</span>
									</button>
								</>
							) : (
								<>
									<div className="flex items-center gap-2 relative shrink-0" ref={statusDropdownRef}>
										<button
											type="button"
											onClick={() => setIsStatusDropdownOpen(!isStatusDropdownOpen)}
											className="px-3.5 py-2 bg-slate-100/90 text-primary font-semibold text-xs border border-outline-variant/40 rounded-xl outline-none cursor-pointer flex items-center gap-2 hover:bg-slate-200/70 transition-all shadow-xs"
										>
											<Filter size={14} className="text-muted-foreground" />
											<span>
												{statusFilter.includes('ALL') ? 'All Statuses' : `${statusFilter.length} Status Selected`}
											</span>
											<ChevronDown size={14} className={`transition-transform duration-200 text-muted-foreground ${isStatusDropdownOpen ? 'rotate-180 text-accent' : ''}`} />
										</button>

										{isStatusDropdownOpen && (
											<div className="absolute right-0 top-full mt-2 w-48 bg-background border border-border/80 rounded-2xl p-1.5 shadow-2xl z-50 space-y-1">
												{[
													{ id: 'ALL', label: 'All Statuses', dot: 'bg-primary' },
													{ id: 'Online', label: 'Online', dot: 'bg-emerald-500' },
													{ id: 'Sleep', label: 'Sleep', dot: 'bg-amber-500' },
													{ id: 'Offline', label: 'Offline', dot: 'bg-muted-foreground' },
												].map((option) => {
													const isSelected = statusFilter.includes(option.id);
													return (
														<div key={option.id} onClick={() => {
															if (option.id === 'ALL') { setStatusFilter(['ALL']); return; }
															let cur = statusFilter.includes('ALL') ? [] : [...statusFilter];
															cur = cur.includes(option.id) ? cur.filter((i) => i !== option.id) : [...cur, option.id];
															setStatusFilter(cur.length === 0 || cur.length === 3 ? ['ALL'] : cur);
														}} className={`px-3 py-2 rounded-xl text-xs font-semibold flex items-center justify-between cursor-pointer select-none ${isSelected ? 'bg-primary/10 text-primary font-bold' : 'text-muted-foreground hover:bg-slate-100'}`}>
															<div className="flex items-center gap-2.5"><span className={`w-2 h-2 rounded-full ${option.dot}`}></span><span>{option.label}</span></div>
														</div>
													);
												})}
											</div>
										)}
									</div>

									<button onClick={() => { setLoading(true); loadDevices(); }} className="px-3.5 py-2 bg-background border border-input text-primary hover:bg-slate-100 rounded-xl text-xs font-semibold flex items-center gap-2 transition-all cursor-pointer">
										<RefreshCw size={14} /> Refresh
									</button>
								</>
							)}
						</div>
					</div>
				</div>

				{/* Devices Table */}
				<div className="overflow-x-auto min-h-[450px]">
					{(() => {
						const isControlPage = activeSubTab === 'devices-control' || activeSubTab === 'control';
						const isReportPage = activeSubTab === 'devices-report' || activeSubTab === 'report' || activeSubTab === 'reports';
						return (
							<table className="w-full text-left border-collapse">
								<thead className="border-b border-border/60 text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground bg-slate-100/80">
									{isReportPage ? (
										<tr>
											<th className="px-3 py-3.5 w-[4%] text-center">#</th>
											<th className="px-6 py-3.5 w-[20%]">Device Name</th>
											<th className="px-6 py-3.5 w-[18%]">Assigned User</th>
											<th className="px-6 py-3.5 w-[15%]">Registered On</th>
											<th className="px-6 py-3.5 w-[15%] text-center">Network Usage</th>
											<th className="px-6 py-3.5 w-[14%] text-center">Condition</th>
											<th className="px-6 py-3.5 w-[14%] text-center">Status</th>
										</tr>
									) : isControlPage ? (
										<tr>
											<th className="px-3 py-3.5 w-[4%] text-center">#</th>
											<th className="px-6 py-3.5 w-[18%]">Device Name</th>
											<th className="px-6 py-3.5 w-[16%]">Username</th>
											<th className="px-6 py-3.5 w-[15%] text-center">Installed Apps</th>
											<th className="px-6 py-3.5 w-[15%] text-center">USB Protection</th>
											<th className="px-6 py-3.5 w-[14%] text-center">Screenshot</th>
											<th className="px-6 py-3.5 w-[12%] text-center">Status</th>
										</tr>
									) : (
										<tr>
											<th className="px-3 py-3.5 w-[5%] text-center">#</th>
											<th className="px-6 py-3.5 w-[20%]">Device Name</th>
											<th className="px-6 py-3.5 w-[16%]">Username</th>
											<th className="px-6 py-3.5 w-[15%]">IP Address</th>
											<th className="px-6 py-3.5 w-[20%]">OS</th>
											<th className="px-6 py-3.5 w-[12%] text-center">Version</th>
											<th className="px-6 py-3.5 w-[12%] text-center">Condition</th>
										</tr>
									)}
								</thead>
								<tbody className="divide-y divide-border/40 text-xs">
									{loading ? (
										<tr><td colSpan={7} className="py-12 text-center text-muted-foreground">Loading devices…</td></tr>
									) : paginatedDevices.length > 0 ? (
										paginatedDevices.map((dev, index) => {
											const sc = statusClasses(dev.status);
											return (
												<tr key={dev.id} onClick={() => !isReportPage && openDevice(dev)} className={`transition-colors group ${isReportPage ? 'cursor-default' : 'hover:bg-slate-100/80 cursor-pointer'}`}>
													<td className="px-3 py-4 text-center font-bold text-muted-foreground/80 font-mono text-[11px]">
														{startIndex + index + 1}
													</td>
													<td className="px-6 py-4">
														<span className={`font-bold text-primary block ${!isReportPage ? 'group-hover:text-accent' : ''} transition-colors`}>{dev.name}</span>
														<span className="text-[11px] text-muted-foreground font-medium">{dev.model}</span>
													</td>
													<td className="px-6 py-4">
														<span className="font-semibold text-primary block">{dev.userName || dev.user}</span>
														{dev.empCode && <span className="text-[11px] text-muted-foreground">{dev.empCode}</span>}
													</td>
													{isReportPage ? (
														<>
															<td className="px-6 py-4">
																<span className="font-semibold text-primary block">{formatDDMMYYYY(dev.registrationDate)}</span>
															</td>
															<td className="px-6 py-4 text-center">
																<span className="font-mono font-semibold text-primary text-[12px]">
																	{dev.networkTotal || `${(((dev.name || 'A').charCodeAt(0) % 35) + 4.2).toFixed(1)} GB`}
																</span>
															</td>
															<td className="px-6 py-4 text-center">
																{(() => {
																	const cond = getDeviceCondition(dev);
																	return (
																		<span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] ${cond.color}`}>
																			<span className={`w-1.5 h-1.5 rounded-full ${cond.dot}`}></span>{cond.label}
																		</span>
																	);
																})()}
															</td>
															<td className="px-6 py-4 text-center">
																<span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] ${sc.pill}`}>
																	<span className={`w-1.5 h-1.5 rounded-full ${sc.dot}`}></span>{dev.status}
																</span>
															</td>
														</>
													) : isControlPage ? (
														<>
															<td className="px-6 py-4 text-center">
																<span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-primary/10 text-primary">
																	{dev.installedApps?.length ?? dev.installedAppsCount ?? 169} Apps
																</span>
															</td>
															<td className="px-6 py-4 text-center">
																<span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${dev.usbBlocking ? 'bg-primary/10 text-primary font-bold' : 'bg-emerald-500/10 text-emerald-600'}`}>
																	{dev.usbBlocking ? 'Blocked' : 'Open'}
																</span>
															</td>
															<td className="px-6 py-4 text-center">
																<span className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${dev.screenshotIntervalMinutes != null ? 'bg-violet-500/10 text-violet-700 font-bold' : 'bg-slate-100 text-muted-foreground'}`}>
																	<Camera size={11} />
																	{dev.screenshotIntervalMinutes != null ? formatScreenshotInterval(dev.screenshotIntervalMinutes) : 'Off'}
																</span>
															</td>
															<td className="px-6 py-4 text-center">
																<span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] ${sc.pill}`}>
																	<span className={`w-1.5 h-1.5 rounded-full ${sc.dot}`}></span>{dev.status}
																</span>
															</td>
														</>
													) : (
														<>
															<td className="px-6 py-4 font-mono text-xs text-muted-foreground font-medium">
																{dev.ip}
																{dev.locationLabel && (
																	<span className="block font-sans text-[11px] text-muted-foreground flex items-center gap-1 mt-0.5">
																		<MapPin size={12} className="text-accent" />{dev.city || dev.country}
																	</span>
																)}
															</td>
															<td className="px-6 py-4"><span className="font-semibold text-primary block">{dev.os}</span></td>
															<td className="px-6 py-4 text-center">
																<span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-mono font-semibold bg-slate-100 text-primary">
																	{dev.agentVersion ? `v${dev.agentVersion}` : '—'}
																</span>
															</td>
															<td className="px-6 py-4 text-center">
																{(() => {
																	const cond = getDeviceCondition(dev);
																	return (
																		<div className="inline-flex flex-col items-center">
																			<span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] ${cond.color}`}>
																				<span className={`w-1.5 h-1.5 rounded-full ${cond.dot}`}></span>{cond.label}
																			</span>
																		</div>
																	);
																})()}
															</td>
														</>
													)}
												</tr>
											);
										})
									) : (
										<tr><td colSpan={7} className="py-12 text-center text-muted-foreground text-xs">No endpoint devices match the filter criteria.</td></tr>
									)}
								</tbody>
							</table>
						);
					})()}
				</div>

				{/* Footer Pagination Bar (Super Admin Dashboard Style) */}
				<div className="p-4 bg-slate-50/80 border-t border-border/80 flex flex-col sm:flex-row sm:items-center justify-between gap-4 text-xs select-none">
					<div className="text-muted-foreground font-medium">
						Showing{' '}
						<span className="font-bold text-primary">
							{filteredDevices.length === 0 ? 0 : startIndex + 1}
						</span>{' '}
						to{' '}
						<span className="font-bold text-primary">
							{Math.min(endIndex, filteredDevices.length)}
						</span>{' '}
						of <span className="font-bold text-primary">{filteredDevices.length}</span> entries
					</div>

					<div className="flex items-center gap-1.5 shrink-0">
						<button
							type="button"
							disabled={currentPage === 1}
							onClick={() => setCurrentPage((prev) => Math.max(prev - 1, 1))}
							className="h-8 w-8 flex justify-center items-center rounded-xl border border-input bg-background font-semibold text-primary disabled:opacity-40 disabled:cursor-not-allowed hover:bg-slate-100 transition-all cursor-pointer"
						>
							<ChevronLeft size={14} />
						</button>

						<div className="flex items-center gap-1">
							{Array.from({ length: totalPages }, (_, i) => i + 1).map((pageNum) => (
								<button
									key={pageNum}
									type="button"
									onClick={() => setCurrentPage(pageNum)}
									className={`h-8 w-8 rounded-xl font-bold transition-all cursor-pointer ${
										currentPage === pageNum
											? 'bg-primary text-primary-foreground shadow-sm'
											: 'bg-background border border-input text-primary hover:bg-slate-100'
									}`}
								>
									{pageNum}
								</button>
							))}
						</div>

						<button
							type="button"
							disabled={currentPage === totalPages || filteredDevices.length === 0}
							onClick={() => setCurrentPage((prev) => Math.min(prev + 1, totalPages))}
							className="h-8 w-8 flex justify-center items-center rounded-xl border border-input bg-background font-semibold text-primary disabled:opacity-40 disabled:cursor-not-allowed hover:bg-slate-100 transition-all cursor-pointer"
						>
							<ChevronRight size={14} />
						</button>
					</div>
				</div>
			</div>

			{/* Device Detail Modal */}
			{inspectDevice && ReactDOM.createPortal(
				<div className="fixed inset-0 z-[99999] flex items-center justify-center p-4 bg-on-surface/40 backdrop-blur-xs">
					<div className="w-[85%] h-[calc(100vh-40px)] bg-white rounded-3xl shadow-2xl overflow-hidden border border-outline-variant/50 flex flex-col">
						{/* Header */}
						<div className="px-lg lg:px-xl py-4 border-b border-outline-variant/50 flex items-center justify-between shrink-0 bg-white z-10">
							<div className="flex items-center gap-4">
								<div className="w-11 h-11 rounded-2xl bg-primary/10 text-primary flex items-center justify-center shadow-sm">
									<span className="material-symbols-outlined text-2xl">{getOsIcon(inspectDevice.osType)}</span>
								</div>
								<div>
									<div className="flex items-center gap-3">
										<h3 className="text-[20px] font-bold text-on-surface">{inspectDevice.name}</h3>
										{(() => { const sc = statusClasses(inspectDevice.status); return (
											<span className={`inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-[12px] font-medium ${sc.pill}`}>
												<span className={`w-2 h-2 rounded-full ${sc.dot}`}></span>{inspectDevice.status}
											</span>
										); })()}
									</div>
									<p className="text-[12px] text-on-surface-variant font-medium">{inspectDevice.manufacturer || 'Enterprise Node'} • {inspectDevice.model}</p>
								</div>
							</div>
							<div className="flex items-center gap-3">
								<button onClick={() => setInspectDevice(null)} className="w-9 h-9 rounded-full hover:bg-surface-container-high text-on-surface-variant flex items-center justify-center cursor-pointer">
									<span className="material-symbols-outlined text-xl">close</span>
								</button>
							</div>
						</div>

						{/* Body */}
						<div className="flex-1 overflow-y-auto p-lg lg:p-xl space-y-6">
							{detailError && <div className="bg-error/10 text-error rounded-2xl px-4 py-3 text-[13px]">{detailError}</div>}

							{/* Assigned User */}
							<div className="bg-gradient-to-r from-accent/15 to-muted/5 p-6 rounded-3xl border border-outline-variant/40 shadow-sm space-y-4">
								<div className="flex items-center gap-4 pb-4 border-b border-outline-variant/50">
									<div className="w-14 h-14 rounded-2xl bg-accent text-on-primary font-bold text-xl flex items-center justify-center shadow-md">
										{(inspectDevice.userName || inspectDevice.user || '?').slice(0, 2).toUpperCase()}
									</div>
									<div className="flex flex-col items-start gap-1">
										<h4 className="text-[24px] font-bold text-on-surface">{inspectDevice.userName || 'Unassigned'}</h4>
									</div>
								</div>
								<div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4 text-[13px] pt-1">
									<Field label="Employee Code" value={inspectDevice.empCode || '—'} mono />
									<Field label="Activated On" value={inspectDevice.activatedOn} />
									<Field label="Email" value={inspectDevice.user} />
								</div>
							</div>

							{detailMode === 'monitor' ? (
								<>
									{/* Performance & Vitals */}
									<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
										<SectionTitle icon="monitoring" text="Real-time Performance & System Vitals" />
										<div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-[13px]">
											<Meter label="CPU Usage" value={inspectDevice.cpuUsage} percent={inspectDevice.cpuPercent} color="#a110b9" />
											<Meter label="RAM Usage" value={inspectDevice.ramUsage} percent={inspectDevice.ramPercent} tw="bg-secondary" />
											<Meter label="Disk Usage" value={inspectDevice.diskUsage} percent={inspectDevice.diskPercent} tw="bg-tertiary" />
										</div>
										<div className="grid grid-cols-3 gap-3 pt-2 text-center">
											<Stat label="Uptime" value={inspectDevice.uptime} />
											<Stat label="Battery" value={inspectDevice.battery} />
											<Stat label="Working Hours" value={inspectDevice.workingHours} />
										</div>
									</div>

									{/* Hardware + OS */}
									<div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
										<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
											<SectionTitle icon="memory" text="Hardware & Device Identity" />
											<div className="grid grid-cols-2 gap-4 text-[13px]">
												<Field label="Device ID" value={inspectDevice.deviceId} mono />
												<Field label="Manufacturer" value={inspectDevice.manufacturer || '—'} />
												<Field label="Model" value={inspectDevice.model} />
												<Field label="Serial Number" value={inspectDevice.serialNumber || '—'} mono />
												<div className="col-span-2"><Field label="Processor" value={inspectDevice.processor || '—'} /></div>
												<Field label="Installed RAM" value={inspectDevice.ram || '—'} />
												<Field label="Storage" value={inspectDevice.storage || '—'} />
											</div>
										</div>
										<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
											<SectionTitle icon="terminal" text="Operating System & Build Details" />
											<div className="grid grid-cols-2 gap-4 text-[13px]">
												<Field label="OS Version" value={inspectDevice.os} />
												<Field label="Build Number" value={inspectDevice.buildNumber || '—'} mono />
												<Field label="Endpoint Version" value={inspectDevice.agentVersion ? `v${inspectDevice.agentVersion}` : '—'} mono />
												<Field label="Last Boot Time" value={inspectDevice.lastBootTime} />
												<Field label="Registration Date" value={inspectDevice.registrationDate} />
												<Field label="Last Inventory Update" value={inspectDevice.lastInventoryUpdate} />
												<Field label="Last Seen" value={inspectDevice.lastSync} />
											</div>
										</div>
									</div>

									{/* Network Telemetry */}
									<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
										<SectionTitle icon="lan" text="Network & Connectivity Telemetry" />
										<div className="grid grid-cols-2 gap-4 text-[13px]">
											<Field label="IP Address" value={inspectDevice.ip} mono />
											<Field label="MAC Address" value={inspectDevice.mac} mono />
											<div className="col-span-2 space-y-2 pt-2 border-t border-outline-variant/30">
												<span className="text-[11px] text-on-surface-variant block uppercase font-medium">Network Usage (7 days)</span>
												<div className="grid grid-cols-3 gap-2 text-center">
													<div className="bg-white p-2.5 rounded-xl border border-outline-variant/30"><span className="text-[12px] text-on-surface-variant block">Received</span><span className="font-bold text-primary">{inspectDevice.networkReceived}</span></div>
													<div className="bg-white p-2.5 rounded-xl border border-outline-variant/30"><span className="text-[12px] text-on-surface-variant block">Sent</span><span className="font-bold text-secondary">{inspectDevice.networkSent}</span></div>
													<div className="bg-white p-2.5 rounded-xl border border-outline-variant/30"><span className="text-[12px] text-on-surface-variant block">Total</span><span className="font-bold text-on-surface">{inspectDevice.networkTotal}</span></div>
												</div>
											</div>
										</div>
									</div>

									{/* Location with Map */}
									<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
										<div className="flex items-center justify-between gap-2">
											<SectionTitle icon="location_on" text={inspectDevice.locationSource === 'GPS' ? 'Precise Location' : 'Approximate Location'} />
											<div className="flex items-center gap-2">
												{inspectDevice.locationSource && (
													<span className={`px-3 py-1 font-bold text-[11px] rounded-full flex items-center gap-1 ${inspectDevice.locationSource === 'GPS' ? 'bg-secondary/10 text-secondary' : 'bg-primary/10 text-primary'}`}>
														<span className="material-symbols-outlined text-[13px]">{inspectDevice.locationSource === 'GPS' ? 'my_location' : 'public'}</span>
														{inspectDevice.locationSource === 'GPS'
															? `GPS${inspectDevice.gpsAccuracyMeters ? ` · ±${Math.round(inspectDevice.gpsAccuracyMeters)}m` : ''}`
															: 'IP (approx)'}
													</span>
												)}
												<button
													type="button"
													onClick={handleRefreshLocation}
													disabled={refreshingLocation}
													className="px-2.5 py-1 bg-white border border-outline-variant/50 rounded-full text-[11px] font-semibold text-primary hover:bg-slate-100 flex items-center gap-1 cursor-pointer disabled:opacity-50"
													title="Re-check device location (auto-refreshes every 1 hour)"
												>
													<RefreshCw size={11} className={refreshingLocation ? 'animate-spin' : ''} />
													{refreshingLocation ? 'Checking…' : 'Refresh'}
												</button>
											</div>
										</div>
										{inspectDevice.latitude != null && inspectDevice.longitude != null ? (
											<div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
												<div className="grid grid-cols-2 gap-4 text-[13px] content-start">
													<Field label="City" value={inspectDevice.city || '—'} />
													<Field label="Region" value={inspectDevice.region || '—'} />
													<Field label="Country" value={inspectDevice.country || '—'} />
													<Field label="Public IP" value={inspectDevice.publicIp || '—'} mono />
													<Field label="Coordinates" value={`${inspectDevice.latitude.toFixed(4)}, ${inspectDevice.longitude.toFixed(4)}`} mono />
													<Field label="Last Checked" value={inspectDevice.locationUpdatedAt ? relativeTime(inspectDevice.locationUpdatedAt) : '—'} />
													<div className="col-span-2 flex items-center gap-4">
														<div>
															<span className="text-[11px] text-on-surface-variant block uppercase font-medium mb-0.5">External Maps</span>
															<div className="flex items-center">
																<a href={`https://www.google.com/maps?q=${inspectDevice.latitude},${inspectDevice.longitude}`} target="_blank" rel="noreferrer" className="text-primary font-semibold text-[13px] hover:underline">Google Maps</a>
															</div>
														</div>
													</div>
												</div>
												<div className="rounded-2xl overflow-hidden border border-outline-variant/40 h-56 bg-surface-container-high">
													<DeviceLocationMap
														latitude={inspectDevice.latitude}
														longitude={inspectDevice.longitude}
														label={[inspectDevice.city, inspectDevice.region].filter(Boolean).join(', ') || inspectDevice.name}
														accuracyMeters={inspectDevice.gpsAccuracyMeters}
														isGps={inspectDevice.locationSource === 'GPS'}
													/>
												</div>
											</div>
										) : (
											<p className="text-[12px] text-on-surface-variant">
												No location yet. It resolves automatically on heartbeat / every 1 hour.
											</p>
										)}
									</div>

									{/* Application Usage */}
									<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
										<SectionTitle icon="hourglass_top" text="Application Usage (Today)" />
										<div className="space-y-3 text-[13px]">
											{(() => {
												const displayUsage = (inspectDevice.appUsage ?? []).filter(
													(item) => !item.applicationName?.toLowerCase().includes('lockapp')
												);
												if (displayUsage.length === 0) {
													return <span className="text-[12px] text-on-surface-variant">No usage recorded today.</span>;
												}
												const top = displayUsage[0]?.durationSeconds || 1;
												const colors = ['bg-primary', 'bg-secondary', 'bg-tertiary', 'bg-outline-variant'];
												return displayUsage.slice(0, 8).map((item, i) => {
													const pct = Math.round((item.durationSeconds / top) * 100);
													return (
														<div key={item.applicationName}>
															<div className="flex justify-between text-[12px] mb-1 font-semibold">
																<span className="text-on-surface">{item.applicationName}</span>
																<span className="text-on-surface-variant font-mono">{formatDuration(item.durationSeconds)}</span>
															</div>
															<div className="w-full h-2 bg-surface-container-high rounded-full overflow-hidden border border-outline-variant/30">
																<div className={`h-full ${colors[i % colors.length]}`} style={{ width: `${pct}%` }}></div>
															</div>
														</div>
													);
												});
											})()}
										</div>
									</div>

									{/* Screenshots (Last 7 Days — Date Folders) */}
									<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
										<div className="flex items-center justify-between flex-wrap gap-2">
											<SectionTitle icon="photo_camera" text={`Screenshots — Last 7 Days (${screenshotsTotal})`} />
											<button
												type="button"
												onClick={() => loadScreenshots(inspectDevice.id)}
												disabled={screenshotsLoading}
												className="px-3 py-1.5 rounded-xl bg-white border border-outline-variant/40 text-[12px] font-semibold text-on-surface hover:bg-surface-container-high transition-colors flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
											>
												<RefreshCw size={13} className={screenshotsLoading ? 'animate-spin' : ''} />
												<span>Refresh</span>
											</button>
										</div>

										{screenshotsLoading && screenshots.length === 0 ? (
											<div className="flex items-center gap-2 text-[12px] text-on-surface-variant py-4">
												<Loader2 size={14} className="animate-spin" />
												<span>Loading screenshots…</span>
											</div>
										) : screenshotFolders.length === 0 ? (
											<p className="text-[12px] text-on-surface-variant">
												No screenshots captured in the last 7 days. Configure the screenshot interval per user in Settings or Device Control.
											</p>
										) : !activeScreenshotFolder ? (
											<div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
												{screenshotFolders.map((folder) => (
													<button
														key={folder.key}
														type="button"
														onClick={() => setSelectedScreenshotFolder(folder.key)}
														className="flex items-center gap-3 p-3.5 bg-white rounded-xl border border-outline-variant/40 hover:border-violet-400 hover:shadow-xs transition-all text-left cursor-pointer group"
													>
														<div className="w-10 h-10 rounded-xl bg-violet-500/10 text-violet-600 flex items-center justify-center shrink-0 group-hover:bg-violet-600 group-hover:text-white transition-colors">
															<Folder size={20} />
														</div>
														<div className="min-w-0 flex-1">
															<span className="text-[13px] font-bold text-on-surface block truncate">
																{folder.name}
															</span>
															<span className="text-[11px] text-on-surface-variant block truncate">
																{folder.shots.length} {folder.shots.length === 1 ? 'image' : 'images'}
																{folder.totalBytes > 0 ? ` · ${formatBytes(folder.totalBytes)}` : ''}
															</span>
														</div>
														<ChevronRight size={15} className="text-on-surface-variant shrink-0" />
													</button>
												))}
											</div>
										) : (
											<div className="space-y-3">
												<div className="flex items-center justify-between flex-wrap gap-2 pb-2 border-b border-outline-variant/30">
													<div className="flex items-center gap-2.5">
														<button
															type="button"
															onClick={() => setSelectedScreenshotFolder(null)}
															className="px-2.5 py-1.5 rounded-lg bg-white border border-outline-variant/40 hover:bg-surface-container-high text-[12px] font-semibold text-on-surface flex items-center gap-1 cursor-pointer"
														>
															<ArrowLeft size={13} />
															<span>Folders</span>
														</button>
														<div className="flex items-center gap-1.5 text-[13px] font-bold text-on-surface">
															<FolderOpen size={16} className="text-violet-600" />
															<span>{activeScreenshotFolder.name}</span>
															<span className="text-[11px] font-medium text-on-surface-variant">
																({activeScreenshotFolder.shots.length} {activeScreenshotFolder.shots.length === 1 ? 'image' : 'images'})
															</span>
														</div>
													</div>
												</div>

												<div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
													{activeScreenshotFolder.shots.map((shot) => (
														<button
															key={shot.id}
															type="button"
															onClick={() => handlePreviewScreenshot(shot)}
															disabled={loadingPreviewId === shot.id}
															className="flex items-center justify-between p-3 bg-white rounded-xl border border-outline-variant/40 hover:border-primary/50 hover:shadow-xs transition-all text-left cursor-pointer disabled:opacity-60"
														>
															<div className="flex items-center gap-2.5 min-w-0">
																<div className="w-8 h-8 rounded-lg bg-violet-500/10 text-violet-600 flex items-center justify-center shrink-0">
																	{loadingPreviewId === shot.id ? <Loader2 size={15} className="animate-spin" /> : <Camera size={15} />}
																</div>
																<div className="min-w-0">
																	<span className="text-[12px] font-semibold text-on-surface block truncate">
																		{formatScreenshotTime(shot.capturedAt)}
																	</span>
																	<span className="text-[11px] text-on-surface-variant block">
																		{shot.width && shot.height ? `${shot.width}×${shot.height}` : 'Medium JPEG'}
																		{shot.fileSize ? ` · ${formatBytes(shot.fileSize)}` : ''}
																	</span>
																</div>
															</div>
															<Eye size={14} className="text-on-surface-variant shrink-0 ml-2" />
														</button>
													))}
												</div>
											</div>
										)}
									</div>
								</>
							) : (
								<>
									{/* Control Mode Sections */}
									{/* Require Startup Sign-in & USB Peripheral Control Row */}
									<div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
										{/* Require Startup Sign-in Option */}
										<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4 flex flex-col justify-between">
											<div className="flex items-center justify-between">
												<SectionTitle icon="shield_person" text="Startup Login Policy" />
												{(() => {
													const a = agentStatusMeta(inspectDevice);
													return (
														<span className={`px-3 py-1 font-bold text-[11px] rounded-full flex items-center gap-1 ${a.cls}`}>
															<span className="material-symbols-outlined text-[13px]">{a.icon}</span>{a.label}
														</span>
													);
												})()}
											</div>
											<div className="p-4 bg-white rounded-2xl border border-outline-variant/30 flex items-center justify-between">
												<div className="flex items-center gap-3">
													<div className={`w-10 h-10 rounded-xl flex items-center justify-center ${loginEachStartup ? 'bg-accent/10 text-accent' : 'bg-surface-container-high text-on-surface-variant'}`}>
														<span className="material-symbols-outlined">{loginEachStartup ? 'lock_clock' : 'how_to_reg'}</span>
													</div>
													<div>
														<span className="font-semibold text-on-surface text-[14px] block">Require sign-in every startup</span>
														<span className="text-[11px] text-on-surface-variant">
															{loginEachStartup
																? 'User must sign in each time the device is turned on.'
																: 'One-time: stays activated after the first sign-in.'} Applies on the next heartbeat.
														</span>
													</div>
												</div>
												<button type="button" onClick={handleToggleLoginPolicy} className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${loginEachStartup ? 'bg-accent' : 'bg-outline-variant'}`}>
													<span className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow-lg transition ${loginEachStartup ? 'translate-x-5' : 'translate-x-0'}`} />
												</button>
											</div>
										</div>

										{/* USB Peripheral Control */}
										<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4 flex flex-col justify-between">
											<div className="flex items-center justify-between">
												<SectionTitle icon="usb" text="USB Peripheral Control" />
												<span className={`px-3 py-1 text-[11px] font-bold rounded-full ${usbBlockingEnabled ? 'bg-primary/10 text-primary' : 'bg-outline-variant/50 text-on-surface-variant'}`}>{usbBlockingEnabled ? 'BLOCKED' : 'OPEN'}</span>
											</div>
											<div className="p-4 bg-white rounded-2xl border border-outline-variant/30 space-y-3">
												<div className="flex items-center gap-3">
													<div className={`w-10 h-10 rounded-xl flex items-center justify-center ${usbBlockingEnabled ? 'bg-primary/10 text-primary' : 'bg-surface-container-high text-on-surface-variant'}`}>
														<span className="material-symbols-outlined">{usbBlockingEnabled ? 'lock' : 'lock_open'}</span>
													</div>
													<div>
														<span className="font-semibold text-on-surface text-[14px] block">USB Storage Blocking</span>
														<span className="text-[11px] text-on-surface-variant">
															{usbBlockingEnabled
																? usbBlockingUntil
																	? `Blocked until ${formatDate(usbBlockingUntil)}`
																	: 'Blocked permanently'
																: 'Pick how long to block, then apply. Takes effect on the next heartbeat.'}
														</span>
													</div>
												</div>
												{usbBlockingEnabled ? (
													<button
														type="button"
														onClick={() => handleSetUsb(false)}
														className="w-full py-2 rounded-xl bg-surface-container-high text-on-surface font-medium text-[13px] hover:bg-surface-container-high/70 cursor-pointer flex items-center justify-center gap-1.5"
													>
														<span className="material-symbols-outlined text-base">lock_open</span> Unblock now
													</button>
												) : (
													<div className="flex items-center gap-2">
														<div className="relative flex-1" ref={usbDropdownRef}>
															<button
																type="button"
																onClick={() => setIsUsbDropdownOpen(!isUsbDropdownOpen)}
																className="w-full bg-slate-100/90 text-primary font-semibold text-[13px] border border-outline-variant/40 rounded-xl px-3.5 py-2 outline-none cursor-pointer flex items-center justify-between gap-2 hover:bg-slate-200/70 transition-all shadow-xs"
															>
																<span>{USB_DURATIONS.find((o) => o.minutes === usbDuration)?.label || '1 hour'}</span>
																<ChevronDown size={14} className={`transition-transform duration-200 text-muted-foreground ${isUsbDropdownOpen ? 'rotate-180 text-accent' : ''}`} />
															</button>
															{isUsbDropdownOpen && (
																<div className="absolute left-0 top-full mt-2 w-full min-w-[160px] bg-background border border-border/80 rounded-2xl p-1.5 shadow-2xl z-50 space-y-1">
																	{USB_DURATIONS.map((o) => {
																		const isSelected = usbDuration === o.minutes;
																		return (
																			<div
																				key={o.minutes}
																				onClick={() => {
																					setUsbDuration(o.minutes);
																					setIsUsbDropdownOpen(false);
																				}}
																				className={`px-3 py-2 rounded-xl text-xs font-semibold flex items-center justify-between cursor-pointer select-none transition-colors ${
																					isSelected ? 'bg-primary/10 text-primary font-bold' : 'text-muted-foreground hover:bg-slate-100 hover:text-primary'
																				}`}
																			>
																				<span>{o.label}</span>
																				{isSelected && <Check size={14} className="text-primary" />}
																			</div>
																		);
																	})}
																</div>
															)}
														</div>
														<button
															type="button"
															onClick={() => handleSetUsb(true, usbDuration === 0 ? null : usbDuration)}
															className="px-3.5 py-2 bg-accent text-on-primary font-medium text-[13px] rounded-xl hover:bg-primary/90 cursor-pointer whitespace-nowrap"
														>
															Block USB
														</button>
													</div>
												)}
											</div>
										</div>
									</div>

									{/* Screenshot Configuration */}
									<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
										<div className="flex items-center justify-between flex-wrap gap-2">
											<SectionTitle icon="photo_camera" text="Screenshot Configuration" />
											<span className={`px-3 py-1 text-[11px] font-bold rounded-full flex items-center gap-1.5 ${screenshotInterval != null ? 'bg-violet-500/10 text-violet-700' : 'bg-outline-variant/50 text-on-surface-variant'}`}>
												<Camera size={12} />
												{screenshotInterval != null ? `EVERY ${formatScreenshotInterval(screenshotInterval).toUpperCase()}` : 'DISABLED'}
											</span>
										</div>
										<div className="p-4 bg-white rounded-2xl border border-outline-variant/30 space-y-3">
											<div className="flex items-center justify-between flex-wrap gap-3">
												<div className="flex items-center gap-3">
													<div className={`w-10 h-10 rounded-xl flex items-center justify-center ${screenshotInterval != null ? 'bg-violet-500/10 text-violet-600' : 'bg-surface-container-high text-on-surface-variant'}`}>
														<Camera size={18} />
													</div>
													<div>
														<span className="font-semibold text-on-surface text-[14px] block">Periodic Screen Capture</span>
														<span className="text-[11px] text-on-surface-variant">
															{screenshotInterval != null
																? `Captures a medium-quality screenshot every ${formatScreenshotInterval(screenshotInterval)} (last 7 days kept). Applies on the next heartbeat.`
																: 'Choose a capture interval below to enable medium-quality periodic screenshots (kept for 7 days).'}
														</span>
													</div>
												</div>
												{screenshotInterval != null && (
													<button
														type="button"
														disabled={savingScreenshotConfig}
														onClick={() => handleSetScreenshotInterval(null)}
														className="px-3 py-1.5 rounded-xl bg-rose-500/10 text-rose-600 hover:bg-rose-500/20 font-semibold text-[12px] cursor-pointer disabled:opacity-50 transition-colors"
													>
														Disable
													</button>
												)}
											</div>
											<div className="grid grid-cols-3 sm:grid-cols-6 gap-2 pt-1">
												{SCREENSHOT_INTERVALS.map((opt) => {
													const isActive = screenshotInterval === opt.minutes;
													return (
														<button
															key={opt.minutes}
															type="button"
															disabled={savingScreenshotConfig}
															onClick={() => handleSetScreenshotInterval(opt.minutes)}
															className={`py-2 px-3 rounded-xl text-[13px] font-semibold border transition-all cursor-pointer disabled:opacity-60 flex items-center justify-center gap-1.5 ${
																isActive
																	? 'bg-violet-600 text-white border-violet-600 shadow-xs'
																	: 'bg-slate-50 text-on-surface border-outline-variant/40 hover:bg-violet-50 hover:border-violet-300 hover:text-violet-700'
															}`}
														>
															{isActive && <Check size={13} />}
															<span>{opt.label}</span>
														</button>
													);
												})}
											</div>
										</div>
									</div>

									{/* Website Content Filter */}
									<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
										<div className="flex items-center justify-between">
											<SectionTitle icon="language" text="Website Content Filter" />
											<span className="px-3 py-1 bg-primary/10 text-primary font-bold text-[11px] rounded-full">{blockedDomains.length} BLOCKED</span>
										</div>
										<form onSubmit={handleAddBlockedDomain} className="flex items-center gap-2">
											<input type="text" placeholder="Enter domain to block e.g. tiktok.com" value={newDomainInput} onChange={(e) => setNewDomainInput(e.target.value)} className="flex-1 bg-white border border-outline-variant/40 rounded-xl px-3 py-2 text-[13px] outline-none focus:ring-2 focus:ring-primary/20" />
											<button type="submit" className="px-3.5 py-2 bg-accent text-on-primary font-medium text-[13px] rounded-xl hover:bg-slate-400 cursor-pointer whitespace-nowrap">Block Domain</button>
										</form>
										<div className="flex flex-wrap gap-1.5">
											{blockedDomains.length === 0 && <span className="text-[12px] text-on-surface-variant">No custom domains blocked.</span>}
											{blockedDomains.map((item) => (
												<span key={item.id} className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-error/10 text-error text-[12px] font-mono rounded-lg border border-error/20 font-semibold">
													<span>{item.domain}</span>
													<button type="button" onClick={() => handleRemoveBlockedDomain(item)} className="text-error/70 hover:text-error cursor-pointer flex items-center"><span className="material-symbols-outlined text-xs">close</span></button>
												</span>
											))}
										</div>
									</div>

									{/* Antivirus & Threat Protection */}
									<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
										<div className="flex items-center justify-between">
											<SectionTitle icon="security" text="Antivirus & Threat Protection" />
											{(() => {
												const ws = windowsSecurity(inspectDevice);
												const badge = !ws.reported
													? { txt: 'UNKNOWN', cls: 'bg-outline-variant/50 text-on-surface-variant', icon: 'help' }
													: ws.secured
														? { txt: 'SECURED', cls: 'bg-primary/10 text-primary', icon: 'verified_user' }
														: { txt: 'NOT SECURED', cls: 'bg-error/10 text-error', icon: 'gpp_bad' };
												return (
													<span className={`px-3 py-1 font-bold text-[11px] rounded-full flex items-center gap-1 ${badge.cls}`}>
														<span className="material-symbols-outlined text-[13px]">{badge.icon}</span>{badge.txt}
													</span>
												);
											})()}
										</div>
										{inspectDevice.securityStatusUpdatedAt ? (
											<>
												<div className="grid grid-cols-2 md:grid-cols-3 gap-4 text-[13px]">
													<Field label="Windows Security" value={windowsSecurity(inspectDevice).secured ? 'Secured' : 'Not secured'} />
													<Field label="Real-time Protection" value={boolLabel(inspectDevice.defenderRealtime)} />
													<Field label="Antivirus" value={boolLabel(inspectDevice.defenderAntivirus)} />
													<Field
														label="Definitions"
														value={
															inspectDevice.defenderSignatureVersion
																? `${inspectDevice.defenderSignatureVersion}${
																		inspectDevice.defenderSignatureAgeDays != null
																			? ` (${inspectDevice.defenderSignatureAgeDays}d old)`
																			: ''
																	}`
																: '—'
														}
													/>
													<Field label="Engine Version" value={inspectDevice.defenderEngineVersion || '—'} mono />
													<Field label="Last Quick Scan" value={inspectDevice.defenderLastQuickScan ? relativeTime(inspectDevice.defenderLastQuickScan) : 'Never'} />
													<Field label="Last Full Scan" value={inspectDevice.defenderLastFullScan ? relativeTime(inspectDevice.defenderLastFullScan) : 'Never'} />
												</div>
												<div className="pt-2 border-t border-outline-variant/30 space-y-2">
													<div className="flex items-center justify-between">
														<span className="text-[12px] font-bold text-on-surface-variant uppercase tracking-wider">Threat History</span>
														<span className={`px-2.5 py-0.5 rounded-full font-bold text-[11px] ${(inspectDevice.threats ?? []).some((t) => !t.remediated) ? 'bg-error/10 text-error' : 'bg-primary/10 text-primary'}`}>
															{(inspectDevice.threats ?? []).length} DETECTED
														</span>
													</div>
													<div className="space-y-2 text-[13px] max-h-56 overflow-y-auto pr-1">
														{(inspectDevice.threats ?? []).length === 0 && (
															<span className="text-[12px] text-on-surface-variant">No threats recorded by Defender.</span>
														)}
														{(inspectDevice.threats ?? []).map((t) => {
															const sev = severityMeta(t.severity);
															return (
																<div key={t.id} className="flex items-start justify-between gap-3 p-2.5 bg-white rounded-xl border border-outline-variant/30">
																	<div className="min-w-0">
																		<span className="font-semibold text-on-surface block truncate">{t.name}</span>
																		<span className="text-[11px] text-on-surface-variant block truncate">
																			{t.resource || '—'}{t.detectedAt ? ` · ${formatDate(t.detectedAt)}` : ''}
																		</span>
																	</div>
																	<div className="flex items-center gap-1.5 shrink-0">
																		<span className={`px-2 py-0.5 rounded-md font-bold text-[10px] ${sev.cls}`}>{sev.label}</span>
																		<span className={`px-2 py-0.5 rounded-md font-medium text-[10px] ${t.remediated ? 'bg-primary/10 text-primary' : 'bg-error/10 text-error'}`}>
																			{t.remediated ? 'Quarantined' : 'Active'}
																		</span>
																	</div>
																</div>
															);
														})}
													</div>
												</div>
												<p className="text-[11px] text-on-surface-variant">
													Read-only status from Microsoft Defender · reported {relativeTime(inspectDevice.securityStatusUpdatedAt)}
												</p>
											</>
										) : (
											<p className="text-[12px] text-on-surface-variant">
												No Defender status reported yet.
											</p>
										)}
									</div>

									{/* Installed Applications + Software Management & Remote Push */}
									<div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
										<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
											<SectionTitle icon="apps" text={`Installed Applications (${inspectDevice.installedApps?.length ?? 0})`} />
											<div className="space-y-2 text-[13px] max-h-72 overflow-y-auto pr-1">
												{(inspectDevice.installedApps ?? []).length === 0 && <span className="text-[12px] text-on-surface-variant">No inventory reported yet.</span>}
												{(inspectDevice.installedApps ?? []).map((app) => (
													<div key={app.id} className="flex items-center justify-between p-2.5 bg-white rounded-xl border border-outline-variant/30">
														<div className="min-w-0">
															<span className="font-semibold text-on-surface block truncate">{app.name}</span>
															<span className="text-[11px] text-on-surface-variant">{[app.publisher, app.version].filter(Boolean).join(' · ') || '—'}</span>
														</div>
														<button onClick={() => handleUninstall(app)} title="Uninstall" className="ml-2 p-1.5 w-9 h-9 rounded-lg text-on-surface-variant hover:text-error hover:bg-error/10 cursor-pointer shrink-0">
															<span className="material-symbols-outlined text-lg">delete_sweep</span>
														</button>
													</div>
												))}
											</div>
										</div>

										<div className="bg-surface-container-high/40 p-5 rounded-2xl border border-outline-variant/40 space-y-4">
											<SectionTitle icon="system_update_alt" text="Software Management & Remote Push" />
											<div className="grid grid-cols-1 gap-3">
												<button onClick={() => pushFileRef.current?.click()} className="flex items-center justify-center gap-2 p-3 bg-accent text-on-primary font-semibold text-[13px] rounded-xl hover:bg-primary/90 hover:text-white cursor-pointer">
													<span className="material-symbols-outlined text-base">upload_file</span> Push MSI / EXE Installer
												</button>
												<input ref={pushFileRef} type="file" accept=".msi,.exe" hidden onChange={handlePushInstaller} />
											</div>

											<div className="pt-2 space-y-2">
												<span className="text-[12px] font-bold text-on-surface-variant uppercase tracking-wider block">Recent Commands</span>
												<div className="space-y-2 text-[12px]">
													{(inspectDevice.commands ?? []).length === 0 && <span className="text-[12px] text-on-surface-variant">No software-management commands yet.</span>}
													{(inspectDevice.commands ?? []).slice(0, 8).map((c) => {
														const activeCmd = c.status === 'Pending' || c.status === 'Dispatched';
														const elapsed = activeCmd && c.createdAt ? (nowTick - Date.parse(c.createdAt)) / 1000 : null;
														return (
															<div key={c.id} className="flex items-center justify-between p-2.5 bg-white rounded-xl border border-outline-variant/30">
																<span className="text-on-surface font-medium truncate"><span className="font-semibold">{c.type}</span> — {c.targetAppName || c.packageName || '—'}{c.resultMessage ? <span className="text-on-surface-variant"> · {c.resultMessage}</span> : ''}</span>
																<span className="flex items-center gap-2 shrink-0 ml-2">
																	{elapsed != null && <span className="font-mono text-[11px] text-on-surface-variant">{fmtSecs(elapsed)}</span>}
																	<span className={`px-2.5 py-0.5 rounded-md font-mono font-medium text-[11px] ${c.status === 'Succeeded' ? 'bg-primary/10 text-primary' : c.status === 'Failed' ? 'bg-error/10 text-error' : c.status === 'Cancelled' ? 'bg-surface-container-high text-on-surface-variant' : 'bg-surface-container-high text-on-surface'}`}>{c.status}</span>
																	{activeCmd && (
																		<button
																			type="button"
																			title="Cancel this command"
																			disabled={cancellingCommandId === c.id}
																			onClick={() => handleCancelCommand(c.id)}
																			className="flex items-center justify-center w-6 h-6 rounded-md text-on-surface-variant hover:text-error hover:bg-error/10 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
																		>
																			{cancellingCommandId === c.id ? <Loader2 size={14} className="animate-spin" /> : <StopCircle size={15} />}
																		</button>
																	)}
																</span>
															</div>
														);
													})}
												</div>
											</div>
										</div>
									</div>
								</>
							)}
						</div>
					</div>
				</div>,
				document.body
			)}
			{/* Uninstall Software Confirmation Card Overlay */}
			{uninstallTargetApp && ReactDOM.createPortal(
				<div className="fixed inset-0 z-[100001] flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-sm animate-in fade-in duration-150">
					<div className="relative w-full max-w-md bg-background border border-rose-500/30 rounded-3xl shadow-2xl p-6 space-y-5 animate-in zoom-in-95 duration-150 overflow-hidden">
						{/* Glow Background */}
						<div className="absolute -top-12 -right-12 w-32 h-32 bg-rose-500/10 rounded-full blur-2xl pointer-events-none" />

						<div className="flex items-start gap-4">
							<div className="w-12 h-12 rounded-2xl bg-rose-500/10 text-rose-600 border border-rose-500/20 flex items-center justify-center shrink-0 shadow-sm">
								<Trash2 size={22} />
							</div>
							<div className="flex-1 space-y-1">
								<h3 className="text-lg font-extrabold text-primary tracking-tight">Confirm Software Uninstall</h3>
								<p className="text-xs text-muted-foreground leading-relaxed">
									Are you sure you want to uninstall <strong className="text-primary font-semibold">{uninstallTargetApp.name}</strong> from <strong className="text-primary font-semibold">{inspectDevice?.name}</strong>?
								</p>
							</div>
						</div>

						<div className="p-3.5 rounded-2xl bg-slate-100/90 border border-border/80 text-xs space-y-1.5">
							<div className="flex justify-between text-muted-foreground">
								<span>Target Application:</span>
								<span className="font-bold text-primary">{uninstallTargetApp.name}</span>
							</div>
							{uninstallTargetApp.publisher && (
								<div className="flex justify-between text-muted-foreground">
									<span>Publisher:</span>
									<span className="font-semibold text-primary">{uninstallTargetApp.publisher}</span>
								</div>
							)}
							{uninstallTargetApp.version && (
								<div className="flex justify-between text-muted-foreground">
									<span>Version:</span>
									<span className="font-mono text-primary">{uninstallTargetApp.version}</span>
								</div>
							)}
						</div>

						<div className="pt-2 flex items-center justify-end gap-3">
							<button
								type="button"
								disabled={uninstalling}
								onClick={() => setUninstallTargetApp(null)}
								className="px-4 py-2.5 rounded-xl text-xs font-bold text-muted-foreground hover:text-primary hover:bg-slate-100 transition-colors cursor-pointer"
							>
								Cancel
							</button>
							<button
								type="button"
								disabled={uninstalling}
								onClick={handleConfirmUninstall}
								className="flex items-center gap-2 px-5 py-2.5 bg-rose-600 hover:bg-rose-700 text-white rounded-xl text-xs font-bold shadow-lg shadow-rose-600/20 hover:shadow-xl transition-all transform active:scale-95 disabled:opacity-50 cursor-pointer"
							>
								{uninstalling ? (
									<>
										<RefreshCw size={14} className="animate-spin" />
										<span>Queuing Uninstall...</span>
									</>
								) : (
									<>
										<Trash2 size={14} />
										<span>Confirm Uninstall</span>
									</>
								)}
							</button>
						</div>
					</div>
				</div>,
				document.body
			)}
			{/* Push Software Installation Confirmation Card Overlay */}
			{pendingInstallerFile && ReactDOM.createPortal(
				<div className="fixed inset-0 z-[100001] flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-sm animate-in fade-in duration-150">
					<div className="relative w-full max-w-md bg-background border border-accent/30 rounded-3xl shadow-2xl p-6 space-y-5 animate-in zoom-in-95 duration-150 overflow-hidden">
						{/* Background Ambient Glow */}
						<div className="absolute -top-12 -right-12 w-32 h-32 bg-accent/10 rounded-full blur-2xl pointer-events-none" />

						<div className="flex items-start gap-4">
							<div className="w-12 h-12 rounded-2xl bg-accent/10 text-accent border border-accent/20 flex items-center justify-center shrink-0 shadow-sm">
								<UploadCloud size={22} />
							</div>
							<div className="flex-1 space-y-1">
								<h3 className="text-lg font-extrabold text-primary tracking-tight">Push Software Installation</h3>
								<p className="text-xs text-muted-foreground leading-relaxed">
									Deploy software installer to target device <strong className="text-primary font-semibold">{inspectDevice?.name}</strong>.
								</p>
							</div>
						</div>

						{/* Package Details */}
						<div className="p-3.5 rounded-2xl bg-slate-100/90 border border-border/80 text-xs space-y-1.5">
							<div className="flex justify-between items-center text-muted-foreground">
								<span>Installer Package:</span>
								<span className="font-bold text-primary truncate max-w-[200px]" title={pendingInstallerFile.name}>
									{pendingInstallerFile.name}
								</span>
							</div>
							<div className="flex justify-between items-center text-muted-foreground">
								<span>Package Size:</span>
								<span className="font-mono font-semibold text-primary">{formatBytes(pendingInstallerFile.size)}</span>
							</div>
						</div>

						{/* Silent Switch Input */}
						<div className="space-y-2">
							<label className="text-xs font-bold text-primary block">
								Silent switch for this EXE (e.g. /S). Leave blank for MSI-style.
							</label>
							<input
								type="text"
								value={silentSwitchInput}
								onChange={(e) => setSilentSwitchInput(e.target.value)}
								placeholder="/S"
								className="w-full bg-background border border-input rounded-xl px-4 py-2.5 text-xs font-mono font-bold text-primary placeholder:text-muted-foreground focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent transition-all shadow-xs"
							/>
							<p className="text-[11px] text-muted-foreground leading-normal">
								{pendingInstallerFile.name.toLowerCase().endsWith('.exe')
									? 'EXE installers require silent parameters (e.g. /S, /VERYSILENT, /qn) to run unattended.'
									: 'MSI packages run silently by default. Leave blank or specify custom flags.'}
							</p>
						</div>

						{/* Modal Action Buttons */}
						<div className="pt-2 flex items-center justify-end gap-3">
							<button
								type="button"
								disabled={isUploadingInstaller}
								onClick={() => setPendingInstallerFile(null)}
								className="px-4 py-2.5 rounded-xl text-xs font-bold text-muted-foreground hover:text-primary hover:bg-slate-100 transition-colors cursor-pointer"
							>
								Cancel
							</button>
							<button
								type="button"
								disabled={isUploadingInstaller}
								onClick={handleConfirmPushInstall}
								className="flex items-center gap-2 px-5 py-2.5 bg-accent text-accent-foreground hover:bg-primary hover:text-white rounded-xl text-xs font-bold shadow-lg shadow-accent/20 hover:shadow-xl transition-all transform active:scale-95 disabled:opacity-50 cursor-pointer"
							>
								{isUploadingInstaller ? (
									<>
										<RefreshCw size={14} className="animate-spin" />
										<span>Deploying...</span>
									</>
								) : (
									<>
										<UploadCloud size={14} />
										<span>Confirm & Deploy</span>
									</>
								)}
							</button>
						</div>
					</div>
				</div>,
				document.body
			)}

			{/* Screenshot Image Preview Modal */}
			{previewScreenshot && ReactDOM.createPortal(
				<div
					className="fixed inset-0 z-[100002] flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm animate-in fade-in duration-150"
					onClick={() => setPreviewScreenshot(null)}
				>
					<div
						className="relative max-w-5xl w-full bg-white rounded-3xl shadow-2xl overflow-hidden border border-outline-variant/50 flex flex-col max-h-[92vh]"
						onClick={(e) => e.stopPropagation()}
					>
						<div className="px-6 py-4 border-b border-outline-variant/40 flex items-center justify-between bg-white">
							<div className="flex items-center gap-3">
								<div className="w-9 h-9 rounded-xl bg-violet-500/10 text-violet-600 flex items-center justify-center">
									<Camera size={18} />
								</div>
								<div>
									<h4 className="text-[15px] font-bold text-on-surface">
										Screenshot — {formatDate(previewScreenshot.capturedAt)}
									</h4>
									<p className="text-[11px] text-on-surface-variant">
										{previewScreenshot.width && previewScreenshot.height
											? `${previewScreenshot.width} × ${previewScreenshot.height} px`
											: 'Medium Quality JPEG'}
									</p>
								</div>
							</div>
							<div className="flex items-center gap-2">
								<a
									href={
										previewScreenshot.imageB64?.startsWith('data:')
											? previewScreenshot.imageB64
											: `data:image/jpeg;base64,${previewScreenshot.imageB64}`
									}
									download={`screenshot-${previewScreenshot.id}.jpg`}
									className="px-3 py-1.5 rounded-xl bg-primary text-on-primary text-[12px] font-semibold hover:bg-primary/90 flex items-center gap-1.5"
								>
									<Download size={14} />
									<span>Download</span>
								</a>
								<button
									type="button"
									onClick={() => setPreviewScreenshot(null)}
									className="w-8 h-8 rounded-full hover:bg-surface-container-high text-on-surface-variant flex items-center justify-center cursor-pointer"
								>
									<X size={18} />
								</button>
							</div>
						</div>
						<div className="flex-1 overflow-auto p-4 bg-slate-900 flex items-center justify-center">
							<img
								src={
									previewScreenshot.imageB64?.startsWith('data:')
										? previewScreenshot.imageB64
										: `data:image/jpeg;base64,${previewScreenshot.imageB64}`
								}
								alt={`Screenshot ${previewScreenshot.id}`}
								className="max-w-full max-h-[76vh] object-contain rounded-lg shadow-lg"
							/>
						</div>
					</div>
				</div>,
				document.body
			)}
		</div>
	);
}

function formatUptime(totalSeconds) {
	const days = Math.floor(totalSeconds / 86400);
	const hours = Math.floor((totalSeconds % 86400) / 3600);
	const minutes = Math.floor((totalSeconds % 3600) / 60);
	if (days > 0) return `${days}d ${hours}h`;
	if (hours > 0) return `${hours}h ${minutes}m`;
	return `${minutes}m`;
}

// Derives the management-agent (The Lance Endpoint) install status from the
// device's activation + live status. A device only exists here because its
// agent registered at least once, so "installed" is implied; the states
// distinguish active vs. silent vs. never-signed-in.
function agentStatusMeta(dev) {
	if (!dev.activated) {
		return {
			label: 'NOT ACTIVATED',
			cls: 'bg-outline-variant/50 text-on-surface-variant',
			icon: 'person_off',
			note: 'Installed on this device, but no user has signed in to activate it yet.',
		};
	}
	if (dev.status === 'Online' || dev.status === 'Sleep') {
		return {
			label: 'ACTIVE',
			cls: 'bg-primary/10 text-primary',
			icon: 'verified_user',
			note: 'The Lance Endpoint is installed, activated, and reporting.',
		};
	}
	return {
		label: 'NOT REPORTING',
		cls: 'bg-tertiary/15 text-tertiary',
		icon: 'cloud_off',
		note: 'No recent check-in. The device may be powered off, offline, or the agent removed.',
	};
}

// Windows Security overall posture, from the reported Defender status: secured
// when real-time protection + antivirus are on, definitions are current, and no
// active (unremediated) threats remain.
function windowsSecurity(dev) {
	const reported = dev.securityStatusUpdatedAt != null;
	if (!reported) {
		return { reported: false, secured: false };
	}
	const activeThreats = (dev.threats ?? []).some((t) => !t.remediated);
	const sigOk = dev.defenderSignatureAgeDays == null || dev.defenderSignatureAgeDays <= 7;
	const secured =
		dev.defenderRealtime === true && dev.defenderAntivirus === true && !activeThreats && sigOk;
	return { reported: true, secured };
}

function fmtSecs(s) {
	if (s == null) return '—';
	s = Math.max(0, Math.round(s));
	const m = Math.floor(s / 60);
	const sec = s % 60;
	return m > 0 ? `${m}m ${sec}s` : `${sec}s`;
}

// Label + icon for a session event type (login / logoff / sleep / wake / startup).
function sessionEventShown(e) {
	return ['login', 'logoff', 'logout', 'lock', 'shutdown', 'alert', 'device_on', 'startup', 'power_on', 'sleep', 'wake', 'unlock'].includes((e.type || '').toLowerCase());
}

function sessionEventMeta(type) {
	switch ((type || '').toLowerCase()) {
		case 'login': return { label: 'Login', icon: 'login', color: 'text-emerald-600' };
		case 'logoff':
		case 'logout': return { label: 'Logoff', icon: 'logout', color: 'text-slate-500' };
		case 'device_on':
		case 'startup':
		case 'power_on': return { label: 'Device On', icon: 'power', color: 'text-cyan-600' };
		case 'sleep':
		case 'suspend': return { label: 'Device Sleep', icon: 'bedtime', color: 'text-indigo-500' };
		case 'wake': return { label: 'Device Woke', icon: 'wb_sunny', color: 'text-sky-500' };
		case 'lock': return { label: 'Screen locked', icon: 'lock', color: 'text-amber-500' };
		case 'unlock': return { label: 'Screen unlocked', icon: 'lock_open', color: 'text-blue-500' };
		case 'shutdown': return { label: 'Shutdown', icon: 'power_settings_new', color: 'text-rose-600' };
		case 'alert': return { label: 'Manager alerted', icon: 'notifications_active', color: 'text-rose-600' };
		default: return { label: type || 'Event', icon: 'schedule', color: 'text-on-surface-variant' };
	}
}

function formatDateTime(iso) {
	if (!iso) return '—';
	try {
		return new Date(iso).toLocaleString(undefined, { hour12: true });
	} catch {
		return iso;
	}
}

// Average duration (seconds) of completed commands of a given type, from their
// created->updated span. Null if there's no history yet.
function commandAvgSeconds(commands, type) {
	const done = (commands ?? []).filter(
		(c) => c.type === type && (c.status === 'Succeeded' || c.status === 'Failed') && c.createdAt && c.updatedAt,
	);
	if (done.length === 0) return null;
	const durs = done.map((c) => Math.max(0, (Date.parse(c.updatedAt) - Date.parse(c.createdAt)) / 1000));
	return durs.reduce((a, b) => a + b, 0) / durs.length;
}

function boolLabel(v) {
	if (v === true) return 'On';
	if (v === false) return 'Off';
	return '—';
}

// Maps a Defender SeverityID to a label + pill classes.
function severityMeta(sev) {
	switch (sev) {
		case 5:
			return { label: 'SEVERE', cls: 'bg-error/15 text-error' };
		case 4:
			return { label: 'HIGH', cls: 'bg-error/10 text-error' };
		case 2:
			return { label: 'MODERATE', cls: 'bg-tertiary/15 text-tertiary' };
		case 1:
			return { label: 'LOW', cls: 'bg-surface-container-high text-on-surface-variant' };
		default:
			return { label: 'UNKNOWN', cls: 'bg-surface-container-high text-on-surface-variant' };
	}
}

const SUMMARY_ICONS = {
	devices: Monitor,
	sensors: Wifi,
	bedtime: Moon,
	cloud_off: WifiOff,
};

function SummaryCard({ title, value, icon, tone, badge, sub }) {
	const IconComp = SUMMARY_ICONS[icon] || Monitor;
	const iconBgClass = tone === 'secondary' ? 'bg-accent/10 text-accent' : tone === 'tertiary' ? 'bg-amber-500/10 text-amber-500' : tone === 'error' ? 'bg-rose-500/10 text-rose-500' : 'bg-primary/10 text-primary';
	return (
		<div className="bg-background/90 backdrop-blur-xl border border-border/80 p-5 rounded-2xl shadow-sm relative overflow-hidden group hover:border-primary/40 transition-all">
			<div className="flex justify-between items-start mb-3">
				<div>
					<h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground mb-1">{title}</h3>
					<p className="text-3xl font-black text-primary">{value}</p>
				</div>
				<div className={`w-9 h-9 ${iconBgClass} rounded-xl flex items-center justify-center`}>
					<IconComp size={18} />
				</div>
			</div>
			<div className="flex items-center gap-2">
				<span className="text-[11px] font-bold text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded-md">{badge}</span>
				<span className="text-[11px] text-muted-foreground font-medium">{sub}</span>
			</div>
		</div>
	);
}

function SectionTitle({ text }) {
	return (
		<h4 className="text-xs font-bold text-primary uppercase tracking-wider flex items-center gap-2">
			<ShieldCheck size={16} className="text-accent" />
			{text}
		</h4>
	);
}

function Field({ label, value, mono }) {
	return (
		<div>
			<span className="text-[10px] text-muted-foreground block uppercase font-bold tracking-wider mb-0.5">{label}</span>
			<span className={`text-primary font-bold text-xs break-all ${mono ? 'font-mono' : ''}`}>{value}</span>
		</div>
	);
}

function Stat({ label, value }) {
	return (
		<div className="bg-background p-3 rounded-xl border border-border/60">
			<span className="text-[10px] text-muted-foreground block uppercase font-bold">{label}</span>
			<span className="font-extrabold text-primary text-xs">{value}</span>
		</div>
	);
}

function Meter({ label, value, percent, color, tw }) {
	const width = `${Math.min(100, Math.max(0, percent || 0))}%`;
	return (
		<div className="p-4 bg-background rounded-xl border border-border/60 space-y-2">
			<div className="flex justify-between items-center text-xs font-bold">
				<span className="text-primary">{label}</span>
				<span style={color ? { color } : undefined}>{value}</span>
			</div>
			<div className="w-full h-2 bg-muted/30 rounded-full overflow-hidden border border-border/40">
				<div className={`h-full ${tw || 'bg-primary'}`} style={{ width, ...(color && !tw ? { backgroundColor: color } : {}) }} />
			</div>
		</div>
	);
}
