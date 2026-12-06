import React, { useState, useMemo, useEffect, useRef } from 'react';
import {
  Search,
  Menu,
  X,
  ChevronDown,
  ChevronRight,
  Copy,
  FileCode,
  Layers,
  Music,
  Sliders,
  Zap,
  Info,
  CheckCircle2,
  Disc,
  Piano,
  BookOpen,
  Code2,
  Activity,
} from 'lucide-react';
import generated from './generated.json';
import { DocEntry, DocSection, RPPNode, InfoBlockItem } from './types';

const RPP_STRUCTURE: RPPNode = generated.structure;
const DOC_DATA: DocSection[] = generated.sections;
const UNRESOLVED_TAGS = new Set(['TODO', 'NOT CLEAR', '语义待验证']);
const COMMENT_PREFIX = '\u002f\u002f ';

function safeCopyToClipboard(text: string): Promise<boolean> {
  if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    return navigator.clipboard.writeText(text).then(
      () => true,
      () => false
    );
  }
  if (typeof document === 'undefined') return Promise.resolve(false);
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.setAttribute('readonly', '');
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try {
    ok = Boolean(document.execCommand('copy'));
  } catch {
    ok = false;
  }
  document.body.removeChild(ta);
  return Promise.resolve(ok);
}

function isUnresolvedEntry(entry: DocEntry): boolean {
  return entry.tags.some((t) => UNRESOLVED_TAGS.has(t));
}

function entryMatchesKey(entry: DocEntry, cleanKey: string): boolean {
  return entry.name
    .split('/')
    .some((part) => part.trim().replace(/[<>]/g, '') === cleanKey);
}

export function parseSubFieldItem(item: string): { val: string | null; desc: string; isFlag: boolean } {
  const match = item.match(/^([+&]|-(?=\d))?(\d+(?:[.-]\d+)?|0x[0-9a-fA-F]+)\s*(?:=|:|-)\s*(.+)$/);
  if (match) {
    const prefix = match[1] || '';
    const token = prefix + match[2];
    const desc = match[3].replace(/^['"](.*)['"]$/, '$1');
    return {
      val: token,
      desc,
      isFlag: prefix === '+' || prefix === '&',
    };
  }
  return { val: null, desc: item, isFlag: false };
}

export function badgeStyleFor(type: string): string {
  const colors: Record<string, string> = {
    string: 'bg-blue-900/40 text-blue-300 border-blue-800',
    int: 'bg-purple-900/40 text-purple-300 border-purple-800',
    float: 'bg-teal-900/40 text-teal-300 border-teal-800',
    bool: 'bg-indigo-900/40 text-indigo-300 border-indigo-800',
    GUID: 'bg-orange-900/40 text-orange-300 border-orange-800',
    chunk: 'bg-gray-700 text-gray-300 border-gray-600',
    TODO: 'bg-yellow-900/20 text-yellow-500 border-yellow-700/50',
    'NOT CLEAR': 'bg-red-900/20 text-red-400 border-red-800/50',
    AUDIO: 'bg-emerald-900/40 text-emerald-300 border-emerald-800',
    MIDI: 'bg-amber-900/40 text-amber-300 border-amber-800',
    DEPRECATED: 'bg-stone-800 text-stone-500 border-stone-700 line-through',
    INFO: 'bg-cyan-900/40 text-cyan-300 border-cyan-800',
    confirmed: 'bg-emerald-900/30 text-emerald-300 border-emerald-800/60',
    documented: 'bg-sky-900/30 text-sky-300 border-sky-800/60',
    unknown: 'bg-yellow-900/20 text-yellow-400 border-yellow-700/50',
    结构已验证: 'bg-emerald-900/30 text-emerald-300 border-emerald-800/60',
    语义待验证: 'bg-yellow-900/20 text-yellow-400 border-yellow-700/50',
  };
  if (colors[type]) return colors[type];
  const low = type.toLowerCase();
  if (low.includes('bool')) return colors.bool;
  if (low.includes('float')) return colors.float;
  if (low.includes('int')) return colors.int;
  return 'bg-gray-800 text-gray-400 border-gray-700';
}

export function formatSidebarTitle(title: string): string {
  const cleaned = title.replace(/[<>]/g, '').replace(/_/g, ' ').trim();
  if (!cleaned) return title;
  const acronyms = new Set(['RPP', 'FX', 'MIDI', 'UI', 'API', 'GUID', 'JSFX', 'VST']);
  return cleaned
    .split(/\s+/)
    .map((word, idx) => {
      const upper = word.toUpperCase();
      if (acronyms.has(upper)) return upper;
      if (idx === 0) return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();
      return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();
    })
    .join(' ');
}

const HighlightText: React.FC<{ text: string | undefined; highlight: string }> = ({ text, highlight }) => {
  if (!text) return null;
  const trimmed = highlight.trim();
  if (!trimmed) return <>{text}</>;
  const escaped = trimmed.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const splitRe = new RegExp(`(${escaped})`, 'gi');
  const parts = text.split(splitRe);
  const lower = trimmed.toLowerCase();
  return (
    <span>
      {parts.map((part, i) =>
        part.toLowerCase() === lower ? (
          <span key={i} className="bg-reaper-warn/20 text-reaper-warn font-bold rounded-sm px-0.5">
            {part}
          </span>
        ) : (
          part
        )
      )}
    </span>
  );
};

const Badge: React.FC<{ type: string; highlight?: string }> = ({ type, highlight }) => (
  <span className={`text-[10px] uppercase font-bold px-1.5 py-0.5 rounded border ${badgeStyleFor(type)} tracking-wider`}>
    {highlight ? <HighlightText text={type} highlight={highlight} /> : type}
  </span>
);

const SectionIcon = ({ id }: { id: string }) => {
  const baseId = id.replace(/^supplement-/, '');
  switch (baseId) {
    case 'entry-point':
      return <FileCode size={18} />;
    case 'project':
      return <Layers size={18} />;
    case 'track':
      return <Music size={18} />;
    case 'item':
      return <Zap size={18} />;
    case 'take':
      return <Disc size={18} />;
    case 'source':
      return <Piano size={18} />;
    case 'fx':
      return <Sliders size={18} />;
    case 'envelope':
      return <Activity size={18} />;
    default:
      return <FileCode size={18} />;
  }
};

const SubFields: React.FC<{ items: string[]; highlight?: string }> = ({ items, highlight }) => {
  const [copiedVal, setCopiedVal] = useState<string | null>(null);
  const parsedItems = items.map(parseSubFieldItem);
  const mappings = parsedItems.filter((i): i is { val: string; desc: string; isFlag: boolean } => i.val !== null);
  const notes = parsedItems.filter((i) => i.val === null);

  const handleCopy = (e: React.MouseEvent, val: string) => {
    e.stopPropagation();
    safeCopyToClipboard(val).then((ok) => {
      if (ok) {
        setCopiedVal(val);
        setTimeout(() => setCopiedVal(null), 1500);
      }
    });
  };

  return (
    <div className="mt-3 text-xs animate-in fade-in duration-300">
      {mappings.length > 0 && (
        <div className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 bg-black/20 p-3 rounded border border-gray-800/50">
          <div className="col-span-2 text-[10px] font-bold text-gray-500 uppercase tracking-widest mb-1">
            Values &amp; Flags
          </div>
          {mappings.map((m, i) => (
            <React.Fragment key={i}>
              <div
                className={`font-mono font-bold text-right cursor-pointer group flex items-center justify-end gap-2 ${
                  m.isFlag ? 'text-reaper-secondary' : 'text-reaper-accent'
                }`}
                onClick={(e) => handleCopy(e, m.val)}
                title="Click to copy value"
              >
                <span className="opacity-0 group-hover:opacity-100 transition-opacity">
                  {copiedVal === m.val ? <CheckCircle2 size={10} /> : <Copy size={10} />}
                </span>
                <span className="group-hover:underline decoration-dotted underline-offset-4 whitespace-nowrap">
                  {highlight ? <HighlightText text={m.val} highlight={highlight} /> : m.val}
                </span>
              </div>
              <div className="text-gray-300 leading-relaxed py-0.5">
                {highlight ? <HighlightText text={m.desc} highlight={highlight} /> : m.desc}
              </div>
            </React.Fragment>
          ))}
        </div>
      )}
      {notes.length > 0 && (
        <div className={`flex flex-col gap-2 ${mappings.length > 0 ? 'mt-3 pt-2 border-t border-gray-800/30' : ''}`}>
          {notes.map((n, i) => (
            <div key={i} className="flex gap-2 text-gray-500 italic px-2">
              <span className="opacity-50 text-reaper-warn">•</span>
              <span>{highlight ? <HighlightText text={n.desc} highlight={highlight} /> : n.desc}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

const IntroBlock: React.FC<{
  title: string;
  items: InfoBlockItem[];
  highlightedLabel?: string | null;
  searchQuery?: string;
}> = ({ title, items, highlightedLabel, searchQuery }) => {
  const itemRefs = useRef<Record<string, HTMLDivElement | null>>({});

  useEffect(() => {
    if (highlightedLabel && itemRefs.current[highlightedLabel]) {
      itemRefs.current[highlightedLabel]?.scrollIntoView({ behavior: 'auto', block: 'center' });
    }
  }, [highlightedLabel]);

  return (
    <div className="mb-8 rounded-lg border border-gray-700 bg-gray-900/50 overflow-hidden">
      <div className="px-4 py-3 border-b border-gray-700 bg-gray-800/50 flex items-center gap-2">
        <Info size={16} className="text-reaper-secondary" />
        <h4 className="font-bold text-sm text-gray-200 uppercase tracking-wide">{title}</h4>
      </div>
      <div className="p-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {items.map((item, idx) => {
          const isTarget = highlightedLabel === item.label;
          return (
            <div
              key={idx}
              ref={(el) => {
                itemRefs.current[item.label] = el;
              }}
              className={`text-sm p-2 rounded transition-all ${
                isTarget ? 'ring-2 ring-reaper-accent bg-reaper-accent/10' : ''
              }`}
            >
              <div className="font-mono font-bold text-reaper-accent mb-1">
                {searchQuery ? <HighlightText text={item.label} highlight={searchQuery} /> : item.label}
              </div>
              <div className="text-gray-400 text-xs leading-relaxed">
                {searchQuery ? <HighlightText text={item.description} highlight={searchQuery} /> : item.description}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

const EntryCard: React.FC<{
  entry: DocEntry;
  highlight?: boolean;
  onHighlightEnd?: () => void;
  searchQuery?: string;
}> = ({ entry, highlight, onHighlightEnd, searchQuery }) => {
  const cardRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (highlight && cardRef.current) {
      cardRef.current.scrollIntoView({ behavior: 'auto', block: 'start' });
      const timer = setTimeout(() => {
        if (onHighlightEnd) onHighlightEnd();
      }, 2000);
      return () => clearTimeout(timer);
    }
  }, [highlight, onHighlightEnd]);

  const copyToClipboard = (e: React.MouseEvent, text: string) => {
    e.stopPropagation();
    void safeCopyToClipboard(text);
  };

  return (
    <div
      ref={cardRef}
      style={{ scrollMarginTop: 110 }}
      className={`mb-4 border rounded-lg transition-all duration-300 ${
        highlight ? 'ring-2 ring-reaper-accent shadow-[0_0_20px_rgba(0,179,134,0.2)]' : ''
      } bg-reaper-panel/40 border-gray-800`}
    >
      <div className="flex items-start justify-between p-4">
        <div className="flex items-start gap-3 overflow-hidden">
          <div
            className={`mt-1 p-1.5 rounded-md transition-colors ${
              entry.isChunk ? 'bg-indigo-500/10 text-indigo-400' : 'bg-reaper-accent/10 text-reaper-accent'
            }`}
          >
            {entry.isChunk ? <Layers size={16} /> : <Zap size={16} />}
          </div>
          <div className="flex flex-col min-w-0">
            <h3 className="font-mono font-bold text-lg truncate flex items-center gap-2 text-gray-100 flex-wrap">
              {searchQuery ? <HighlightText text={entry.name} highlight={searchQuery} /> : entry.name}
              {entry.tags.map((t) => (
                <Badge key={t} type={t} highlight={searchQuery} />
              ))}
            </h3>
            {entry.description && (
              <p className="text-sm text-gray-500 mt-1">
                {searchQuery ? <HighlightText text={entry.description} highlight={searchQuery} /> : entry.description}
              </p>
            )}
          </div>
        </div>
        <div className="flex items-center gap-2 opacity-100 transition-opacity">
          <button
            onClick={(e) => copyToClipboard(e, entry.name)}
            className="p-1.5 hover:bg-white/10 rounded-md text-gray-400 hover:text-white transition-colors"
            title="Copy Name"
          >
            <Copy size={14} />
          </button>
        </div>
      </div>

      <div className="px-4 pb-4">
        <div className="pt-0 border-t border-gray-700/50">
          <div className="mt-4 space-y-4">
            {entry.fields.map((field, idx) => (
              <div
                key={idx}
                className="relative pl-4 border-l-2 border-gray-700 hover:border-reaper-accent transition-colors py-1 group/field"
              >
                <div className="flex items-baseline gap-2 mb-1 flex-wrap">
                  <span className="text-xs font-mono text-reaper-secondary bg-blue-900/20 px-1.5 py-0.5 rounded border border-blue-900/30">
                    {searchQuery ? <HighlightText text={field.label} highlight={searchQuery} /> : field.label}
                  </span>
                  {field.type && <Badge type={field.type} highlight={searchQuery} />}
                  {field.tags && field.tags.map((t) => <Badge key={t} type={t} highlight={searchQuery} />)}
                </div>
                <p className="text-gray-300 text-sm leading-relaxed">
                  {searchQuery ? <HighlightText text={field.description} highlight={searchQuery} /> : field.description}
                </p>
                {field.subFields && field.subFields.length > 0 && (
                  <SubFields items={field.subFields} highlight={searchQuery} />
                )}
              </div>
            ))}
          </div>
          {entry.sourceFile && (
            <div className="mt-4 pt-3 border-t border-gray-800 text-xs text-gray-600 font-mono flex items-center gap-1 justify-end">
              <Info size={12} />
              Source: {entry.sourceFile}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export function resolveNavigationTarget(
  sections: DocSection[],
  cleanKey: string,
  contextId: string
): { sectionId: string; mode: 'entry' | 'intro'; entry?: DocEntry } | null {
  const candidates = [
    sections.find((s) => s.id === contextId),
    sections.find((s) => s.id === `supplement-${contextId}`),
    ...sections,
  ].filter((s): s is DocSection => Boolean(s));
  const seen = new Set<string>();
  for (const sec of candidates) {
    if (seen.has(sec.id)) continue;
    seen.add(sec.id);
    const hit = sec.entries.find((e) => entryMatchesKey(e, cleanKey));
    if (hit) {
      return { sectionId: sec.id, mode: 'entry', entry: hit };
    }
    if (sec.introList && sec.introList.items.some((item) => item.label === cleanKey)) {
      return { sectionId: sec.id, mode: 'intro' };
    }
  }
  return null;
}

const RPPNodeViewer: React.FC<{
  node: RPPNode;
  depth: number;
  onNavigate: (key: string, context: string) => void;
}> = ({ node, depth, onNavigate }) => {
  const [isCollapsed, setIsCollapsed] = useState(false);
  const children = node.children || [];
  const hasChildren = children.length > 0;
  const isChunk = node.key.startsWith('<');
  const displayKey = isChunk && node.key.endsWith('>') ? node.key.slice(0, -1) : node.key;
  const cleanKey = displayKey.replace(/[<>]/g, '').trim();
  const navTarget = node.sectionId ? resolveNavigationTarget(DOC_DATA, cleanKey, node.sectionId) : null;
  const isDocumented = navTarget !== null;

  const keyColorClass = isChunk
    ? isDocumented
      ? 'text-indigo-400'
      : 'text-red-400'
    : isDocumented
      ? 'text-reaper-accent'
      : 'text-red-400';

  const handleKeyClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (isDocumented && node.sectionId) {
      onNavigate(cleanKey, node.sectionId);
    }
  };

  const toggleCollapse = (e: React.MouseEvent) => {
    e.stopPropagation();
    setIsCollapsed(!isCollapsed);
  };

  return (
    <div className="font-mono text-sm leading-relaxed whitespace-nowrap">
      <div
        className="flex items-start hover:bg-white/5 transition-colors rounded-sm px-1 -mx-1"
        style={{ paddingLeft: `${depth * 1.5}rem` }}
        onClick={isChunk ? toggleCollapse : undefined}
      >
        <span className="w-5 flex-shrink-0 text-gray-500 flex items-center justify-center cursor-pointer">
          {isChunk && (
            <button onClick={toggleCollapse} className="hover:text-white">
              {isCollapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
            </button>
          )}
        </span>

        <div className="flex-1 flex gap-3">
          <span
            className={`${keyColorClass} font-bold ${
              isDocumented ? 'hover:underline decoration-dotted cursor-pointer' : 'cursor-default opacity-80'
            }`}
            onClick={isDocumented ? handleKeyClick : undefined}
            title={isDocumented ? 'Go to definition' : 'Definition not found in API Reference'}
          >
            {displayKey}
          </span>

          {node.values && <span className="text-gray-300 truncate max-w-md">{node.values}</span>}

          {node.comment && (
            <span className="text-gray-600 italic">
              {COMMENT_PREFIX}
              {node.comment}
            </span>
          )}

          {isCollapsed && isChunk && (
            <span className="text-gray-600 bg-gray-800 px-1 rounded text-xs self-center">... &gt;</span>
          )}
        </div>
      </div>

      {isChunk && !isCollapsed && (
        <div className="relative">
          <div
            className="absolute border-l border-gray-800 h-full"
            style={{ left: `${depth * 1.5 + 0.6}rem`, top: 0 }}
          />
          {hasChildren &&
            children.map((child, idx) => (
              <RPPNodeViewer key={idx} node={child} depth={depth + 1} onNavigate={onNavigate} />
            ))}
          <div
            className="text-indigo-400/50 hover:text-indigo-400 pl-7"
            style={{ paddingLeft: `${depth * 1.5 + 1.25}rem` }}
          >
            &gt;
          </div>
        </div>
      )}
    </div>
  );
};

export function filterSectionsData(
  sections: DocSection[],
  rawQuery: string,
  showTodos: boolean
): Array<{ section: DocSection; visibleEntries: DocEntry[]; hiddenTodoCount: number; introItems: InfoBlockItem[] }> {
  const trimmed = rawQuery.trim().toLowerCase();
  const results: Array<{
    section: DocSection;
    visibleEntries: DocEntry[];
    hiddenTodoCount: number;
    introItems: InfoBlockItem[];
  }> = [];

  for (const section of sections) {
    const matchedEntries = !trimmed
      ? section.entries
      : section.entries.filter((e) => {
          const matchesName = e.name.toLowerCase().includes(trimmed);
          const matchesDesc = Boolean(e.description && e.description.toLowerCase().includes(trimmed));
          const matchesTags = e.tags.some((t) => t.toLowerCase().includes(trimmed));
          const matchesFields = e.fields.some(
            (f) =>
              f.label.toLowerCase().includes(trimmed) ||
              f.description.toLowerCase().includes(trimmed) ||
              Boolean(f.type && f.type.toLowerCase().includes(trimmed)) ||
              Boolean(f.tags && f.tags.some((ft) => ft.toLowerCase().includes(trimmed))) ||
              Boolean(f.subFields && f.subFields.some((sf) => sf.toLowerCase().includes(trimmed)))
          );
          return matchesName || matchesDesc || matchesTags || matchesFields;
        });

    const visibleEntries = showTodos ? matchedEntries : matchedEntries.filter((e) => !isUnresolvedEntry(e));
    const hiddenTodoCount = showTodos ? 0 : matchedEntries.length - visibleEntries.length;
    const rawIntro = section.introList ? section.introList.items : [];
    const introItems = !trimmed
      ? rawIntro
      : rawIntro.filter(
          (it) =>
            it.label.toLowerCase().includes(trimmed) ||
            it.description.toLowerCase().includes(trimmed) ||
            Boolean(section.introList && section.introList.title.toLowerCase().includes(trimmed))
        );

    if (visibleEntries.length > 0 || introItems.length > 0) {
      results.push({ section, visibleEntries, hiddenTodoCount, introItems });
    }
  }
  return results;
}

export default function App() {
  const [activeTab, setActiveTab] = useState<'docs' | 'structure'>('structure');
  const [activeSection, setActiveSection] = useState(DOC_DATA[0].id);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [showTodos, setShowTodos] = useState(true);
  const [highlightedParam, setHighlightedParam] = useState<string | null>(null);
  const docsScrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileMenuOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [mobileMenuOpen]);

  const filteredSections = useMemo(
    () => filterSectionsData(DOC_DATA, searchQuery, showTodos),
    [searchQuery, showTodos]
  );

  const visibleParamCount = useMemo(
    () => filteredSections.reduce((acc, item) => acc + item.visibleEntries.length, 0),
    [filteredSections]
  );

  const scrollToSection = (id: string) => {
    setHighlightedParam(null);
    setActiveTab('docs');
    setActiveSection(id);
    setMobileMenuOpen(false);
    setTimeout(() => {
      const el = document.getElementById(id);
      if (el) el.scrollIntoView({ behavior: 'smooth' });
    }, 20);
  };

  const handleStructureNavigation = (key: string, contextId: string) => {
    const resolved = resolveNavigationTarget(DOC_DATA, key, contextId);
    if (!resolved) return;
    setActiveTab('docs');
    setSearchQuery('');
    setMobileMenuOpen(false);
    if (resolved.entry && isUnresolvedEntry(resolved.entry) && !showTodos) {
      setShowTodos(true);
    }
    setActiveSection(resolved.sectionId);
    setHighlightedParam(key);
    if (resolved.mode === 'intro') {
      setTimeout(() => {
        const el = document.getElementById(resolved.sectionId);
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }, 40);
      setTimeout(() => setHighlightedParam(null), 2200);
    }
  };

  const renderSidebarContent = () => (
    <>
      <div className="p-4">
        <div className="relative group">
          <Search
            className="absolute left-3 top-2.5 text-gray-500 group-focus-within:text-reaper-accent transition-colors"
            size={16}
          />
          <input
            type="text"
            placeholder="Search anything (names, tags, fields)..."
            value={searchQuery}
            onChange={(e) => {
              if (activeTab !== 'docs') setActiveTab('docs');
              setSearchQuery(e.target.value);
              docsScrollRef.current?.scrollTo({ top: 0 });
            }}
            className="w-full bg-reaper-panel border border-gray-700 rounded-lg py-2 pl-10 pr-4 text-sm focus:outline-none focus:border-reaper-accent focus:ring-1 focus:ring-reaper-accent transition-all placeholder-gray-600"
          />
        </div>
      </div>
      <nav className="flex-1 overflow-y-auto px-4 pb-6 space-y-1 custom-scrollbar">
        {DOC_DATA.map((section) => (
          <button
            key={section.id}
            onClick={() => scrollToSection(section.id)}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-md text-sm transition-all duration-200 group ${
              activeSection === section.id && activeTab === 'docs'
                ? 'bg-reaper-accent text-black font-semibold shadow-md'
                : 'text-gray-400 hover:bg-white/5 hover:text-white'
            }`}
          >
            <span
              className={
                activeSection === section.id && activeTab === 'docs'
                  ? 'text-black'
                  : 'text-gray-500 group-hover:text-gray-300'
              }
            >
              <SectionIcon id={section.id} />
            </span>
            {formatSidebarTitle(section.title)}
          </button>
        ))}
      </nav>
    </>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-reaper-dark text-gray-200">
      <aside className="hidden md:flex flex-col w-72 border-r border-gray-800 bg-[#181818] flex-shrink-0">
        <div className="p-6 border-b border-gray-800 flex items-center gap-3">
          <div className="w-8 h-8 bg-reaper-accent rounded flex items-center justify-center text-black font-bold text-xl shadow-[0_0_15px_rgba(0,179,134,0.3)]">
            R
          </div>
          <div>
            <h1 className="font-bold tracking-tight text-white">ReaperDoc</h1>
            <small title={generated.meta.schema_sha256}>
              Schema {generated.meta.schema_version} · {generated.meta.schema_sha256.slice(0, 8)}
            </small>
            <p className="text-xs text-gray-500 font-mono">v0.2</p>
          </div>
        </div>
        {renderSidebarContent()}
        <div className="p-4 border-t border-gray-800 text-xs text-gray-600 text-center">Parser API Reference</div>
      </aside>

      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div className="fixed inset-0 bg-black/70" onClick={() => setMobileMenuOpen(false)} />
          <aside className="relative z-10 flex flex-col w-72 max-w-[85vw] h-full border-r border-gray-800 bg-[#181818]">
            <div className="p-4 border-b border-gray-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 bg-reaper-accent rounded flex items-center justify-center text-black font-bold text-sm">
                  R
                </div>
                <span className="font-bold text-white">ReaperDoc</span>
              </div>
              <button
                onClick={() => setMobileMenuOpen(false)}
                aria-label="Close navigation menu"
                className="p-2 text-gray-400 hover:text-white"
              >
                <X size={20} />
              </button>
            </div>
            {renderSidebarContent()}
          </aside>
        </div>
      )}

      <main className="flex-1 flex flex-col h-full relative">
        <header className="md:hidden flex items-center justify-between p-4 border-b border-gray-800 bg-[#181818] z-20 sticky top-0">
          <div className="flex items-center gap-2">
            <div className="w-6 h-6 bg-reaper-accent rounded flex items-center justify-center text-black font-bold text-sm">
              R
            </div>
            <span className="font-bold">ReaperDoc</span>
          </div>
          <button
            onClick={() => setMobileMenuOpen(true)}
            aria-label="Open navigation menu"
            className="p-2 text-gray-400 hover:text-white"
          >
            <Menu size={24} />
          </button>
        </header>

        <div className="flex border-b border-gray-800 bg-[#181818]">
          <button
            onClick={() => setActiveTab('structure')}
            className={`flex-1 md:flex-none md:w-48 py-3 text-sm font-medium flex items-center justify-center gap-2 border-b-2 transition-colors ${
              activeTab === 'structure'
                ? 'border-reaper-accent text-white bg-white/5'
                : 'border-transparent text-gray-400 hover:text-white hover:bg-white/5'
            }`}
          >
            <Code2 size={16} />
            Project Structure
          </button>
          <button
            onClick={() => setActiveTab('docs')}
            className={`flex-1 md:flex-none md:w-48 py-3 text-sm font-medium flex items-center justify-center gap-2 border-b-2 transition-colors ${
              activeTab === 'docs'
                ? 'border-reaper-accent text-white bg-white/5'
                : 'border-transparent text-gray-400 hover:text-white hover:bg-white/5'
            }`}
          >
            <BookOpen size={16} />
            API Reference
          </button>
        </div>

        <div className="flex-1 overflow-hidden relative">
          {activeTab === 'docs' && (
            <div
              ref={docsScrollRef}
              className="h-full overflow-y-auto custom-scrollbar p-4 md:p-8 lg:px-12 max-w-7xl mx-auto w-full relative animate-in fade-in zoom-in-95 duration-200"
            >
              <div className="sticky top-0 z-20 mb-8 -mx-4 sm:-mx-8 px-4 sm:px-8 py-4 bg-[#1e1e1e]/85 backdrop-blur-xl border-b border-white/5 flex justify-between items-center shadow-2xl transition-all">
                <div className="flex items-center gap-3">
                  <div className="p-2 bg-reaper-accent/10 rounded-md text-reaper-accent">
                    <Layers size={18} />
                  </div>
                  <div className="flex flex-col">
                    <span className="text-[10px] font-bold text-gray-500 uppercase tracking-widest">Parameters</span>
                    <span className="text-xl font-mono font-bold text-white leading-none">{visibleParamCount}</span>
                  </div>
                </div>

                <button
                  onClick={() => setShowTodos(!showTodos)}
                  className={`group flex items-center gap-3 px-4 py-2 rounded-md text-xs font-bold uppercase tracking-wider border transition-all duration-300 ${
                    showTodos
                      ? 'bg-reaper-accent/10 text-reaper-accent border-reaper-accent/50 shadow-[0_0_15px_rgba(0,179,134,0.2)]'
                      : 'bg-gray-800/50 text-gray-500 border-gray-700 hover:bg-gray-800 hover:text-gray-300'
                  }`}
                >
                  <div
                    className={`w-2 h-2 rounded-full transition-all duration-300 ${
                      showTodos ? 'bg-reaper-accent shadow-[0_0_8px_#00b386]' : 'bg-gray-600'
                    }`}
                  />
                  {showTodos ? 'TODOs Visible' : 'TODOs Hidden'}
                </button>
              </div>

              <p className="mb-6 text-sm text-gray-400 leading-relaxed">
                Synchronized directly from schema/rpp/spec.json. Field notes distinguish verified host behavior from
                structural evidence and unresolved definitions.
              </p>

              {filteredSections.map(({ section, visibleEntries, hiddenTodoCount, introItems }) => (
                <div key={section.id} id={section.id} className="mb-16 scroll-mt-24">
                  <div className="mb-6 pb-4 border-b border-gray-800">
                    <h2 className="text-3xl font-bold text-white tracking-tight flex items-center gap-3">
                      <span className="text-reaper-accent opacity-50">
                        <SectionIcon id={section.id} />
                      </span>
                      {section.title}
                    </h2>
                    <div className="flex items-center gap-4 mt-2">
                      <h3 className="text-reaper-secondary font-mono text-sm uppercase tracking-wider font-semibold">
                        {section.subtitle}
                      </h3>
                      {section.description && <span className="text-gray-600 text-sm">• {section.description}</span>}
                    </div>
                  </div>

                  {section.introList && introItems.length > 0 && (
                    <IntroBlock
                      title={section.introList.title}
                      items={introItems}
                      highlightedLabel={section.id === activeSection ? highlightedParam : null}
                      searchQuery={searchQuery}
                    />
                  )}

                  <div className="grid grid-cols-1 gap-4">
                    {visibleEntries.map((entry, idx) => (
                      <EntryCard
                        key={idx}
                        entry={entry}
                        searchQuery={searchQuery}
                        highlight={
                          section.id === activeSection &&
                          Boolean(highlightedParam) &&
                          entryMatchesKey(entry, highlightedParam!)
                        }
                        onHighlightEnd={() => setHighlightedParam(null)}
                      />
                    ))}
                  </div>

                  {hiddenTodoCount > 0 && (
                    <div className="mt-4 text-center text-xs text-gray-600 italic">
                      {hiddenTodoCount} hidden TODO/Unclear items
                    </div>
                  )}
                </div>
              ))}

              <footer className="mt-20 pt-10 border-t border-gray-800 text-center text-gray-600 text-sm mb-10">
                <p>Generated from source code annotations.</p>
                <p className="mt-2 text-xs font-mono">.RPP Parser API Reference</p>
              </footer>
            </div>
          )}

          {activeTab === 'structure' && (
            <div className="h-full overflow-y-auto custom-scrollbar p-4 md:p-8 animate-in fade-in zoom-in-95 duration-200 bg-[#1e1e1e]">
              <div className="max-w-4xl mx-auto">
                <div className="mb-6 p-4 bg-blue-900/20 border border-blue-900/50 rounded-lg text-sm text-blue-200 flex items-start gap-3">
                  <Info className="flex-shrink-0 mt-0.5" size={18} />
                  <div>
                    <h4 className="font-bold mb-1">Interactive Project Map</h4>
                    <p>
                      This is a visualization of the sample .RPP project structure. Click on any{' '}
                      <span className="text-reaper-accent font-mono font-bold">highlighted tag</span> to jump directly
                      to its definition. Items in <span className="text-red-400 font-mono font-bold">red</span> are
                      currently undocumented.
                    </p>
                  </div>
                </div>

                <div className="font-mono bg-[#181818] p-6 rounded-lg border border-gray-800 shadow-xl overflow-x-auto">
                  <RPPNodeViewer node={RPP_STRUCTURE} depth={0} onNavigate={handleStructureNavigation} />
                </div>
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
