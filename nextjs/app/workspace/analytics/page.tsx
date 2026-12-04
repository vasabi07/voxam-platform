"use client"

import { useState, useEffect, useCallback } from "react"
import { PageHeader } from "@/components/workspace/PageHeader"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import {
    Brain,
    TrendingUp,
    TrendingDown,
    Minus,
    AlertTriangle,
    BookOpen,
    Target,
    Lightbulb,
    Eye,
    Clock,
    Loader2,
} from "lucide-react"
import {
    getUserDocuments,
    getMasteryOverview,
    getMasteryConcepts,
    getMasterySuggestions,
    getMasteryMentalMap,
    getMasteryHistory,
} from "./actions"
import {
    ResponsiveContainer,
    Treemap,
    Tooltip as RechartsTooltip,
} from "recharts"

// ─── Types ───────────────────────────────────────

type Doc = { id: string; title: string; fileName: string | null; createdAt: Date }

type Overview = {
    total_concepts: number
    mastered: number
    learning: number
    weak: number
    unseen: number
    overall_mastery: number
}

type Concept = {
    name: string
    type: string
    difficulty: string
    description: string
    mastery: number
    trend: string
    attempts: number
    last_seen: string | null
}

type Suggestion = {
    prerequisite_gaps: { concept: string; needed_for: string; current_score: number }[]
    decay_alerts: { concept: string; original_score: number; last_seen: string }[]
    unexplored: { concept: string; type: string; difficulty: string }[]
}

type GraphNode = {
    id: string
    label: string
    type: string
    difficulty: string
    mastery: number
    trend: string
    attempts: number
}

type GraphEdge = {
    source: string
    target: string
    type: string
}

type MentalMap = { nodes: GraphNode[]; edges: GraphEdge[] }

// ─── Helpers ─────────────────────────────────────

function masteryColor(score: number): string {
    if (score >= 0.8) return "bg-emerald-500"
    if (score >= 0.5) return "bg-amber-500"
    if (score > 0) return "bg-red-500"
    return "bg-zinc-300 dark:bg-zinc-700"
}

function masteryLabel(score: number): string {
    if (score >= 0.8) return "Mastered"
    if (score >= 0.5) return "Learning"
    if (score > 0) return "Weak"
    return "Unseen"
}

function trendIcon(trend: string) {
    if (trend === "improving") return <TrendingUp className="h-3.5 w-3.5 text-emerald-500" />
    if (trend === "declining") return <TrendingDown className="h-3.5 w-3.5 text-red-500" />
    if (trend === "new" || trend === "unseen") return <Eye className="h-3.5 w-3.5 text-zinc-400" />
    return <Minus className="h-3.5 w-3.5 text-zinc-400" />
}

// ─── Components ──────────────────────────────────

function MasteryOverview({ data }: { data: Overview }) {
    const pct = Math.round(data.overall_mastery * 100)

    return (
        <Card>
            <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">Overall Mastery</CardTitle>
            </CardHeader>
            <CardContent>
                <div className="flex items-center gap-6">
                    <div className="relative h-24 w-24 flex-shrink-0">
                        <svg className="h-24 w-24 -rotate-90" viewBox="0 0 100 100">
                            <circle cx="50" cy="50" r="42" strokeWidth="8" stroke="currentColor" fill="none" className="text-muted/20" />
                            <circle cx="50" cy="50" r="42" strokeWidth="8" stroke="currentColor" fill="none"
                                className={pct >= 70 ? "text-emerald-500" : pct >= 40 ? "text-amber-500" : "text-red-500"}
                                strokeDasharray={`${pct * 2.64} 264`}
                                strokeLinecap="round"
                            />
                        </svg>
                        <span className="absolute inset-0 flex items-center justify-center text-xl font-bold">{pct}%</span>
                    </div>
                    <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
                        <span className="text-muted-foreground">Mastered</span>
                        <span className="font-medium text-emerald-500">{data.mastered}</span>
                        <span className="text-muted-foreground">Learning</span>
                        <span className="font-medium text-amber-500">{data.learning}</span>
                        <span className="text-muted-foreground">Weak</span>
                        <span className="font-medium text-red-500">{data.weak}</span>
                        <span className="text-muted-foreground">Unseen</span>
                        <span className="font-medium text-zinc-400">{data.unseen}</span>
                        <span className="text-muted-foreground">Total</span>
                        <span className="font-medium">{data.total_concepts}</span>
                    </div>
                </div>
            </CardContent>
        </Card>
    )
}

function StudySuggestions({ data }: { data: Suggestion }) {
    const hasContent = data.prerequisite_gaps.length > 0 || data.decay_alerts.length > 0 || data.unexplored.length > 0

    if (!hasContent) {
        return (
            <Card>
                <CardHeader className="pb-2">
                    <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-2">
                        <Lightbulb className="h-4 w-4" /> Study Suggestions
                    </CardTitle>
                </CardHeader>
                <CardContent>
                    <p className="text-sm text-muted-foreground">Take some exams to get personalized study suggestions.</p>
                </CardContent>
            </Card>
        )
    }

    return (
        <Card>
            <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-2">
                    <Lightbulb className="h-4 w-4" /> Study Suggestions
                </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
                {data.prerequisite_gaps.length > 0 && (
                    <div>
                        <p className="text-xs font-semibold uppercase text-red-500 mb-1.5 flex items-center gap-1">
                            <AlertTriangle className="h-3 w-3" /> Prerequisite Gaps
                        </p>
                        <div className="space-y-1">
                            {data.prerequisite_gaps.map((g, i) => (
                                <div key={i} className="text-sm flex items-center gap-1.5">
                                    <span className="font-medium">{g.concept}</span>
                                    <span className="text-muted-foreground">needed for</span>
                                    <span className="font-medium">{g.needed_for}</span>
                                    <Badge variant="outline" className="text-xs ml-auto">{Math.round(g.current_score * 100)}%</Badge>
                                </div>
                            ))}
                        </div>
                    </div>
                )}

                {data.decay_alerts.length > 0 && (
                    <div>
                        <p className="text-xs font-semibold uppercase text-amber-500 mb-1.5 flex items-center gap-1">
                            <Clock className="h-3 w-3" /> Forgetting Soon
                        </p>
                        <div className="space-y-1">
                            {data.decay_alerts.map((a, i) => (
                                <div key={i} className="text-sm flex items-center gap-1.5">
                                    <span className="font-medium">{a.concept}</span>
                                    <span className="text-muted-foreground">was {a.original_score}%</span>
                                </div>
                            ))}
                        </div>
                    </div>
                )}

                {data.unexplored.length > 0 && (
                    <div>
                        <p className="text-xs font-semibold uppercase text-blue-500 mb-1.5 flex items-center gap-1">
                            <BookOpen className="h-3 w-3" /> Unexplored Topics
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                            {data.unexplored.map((u, i) => (
                                <Badge key={i} variant="secondary" className="text-xs">
                                    {u.concept}
                                    <span className="ml-1 text-muted-foreground">{u.difficulty}</span>
                                </Badge>
                            ))}
                        </div>
                    </div>
                )}
            </CardContent>
        </Card>
    )
}

function ConceptTable({ concepts }: { concepts: Concept[] }) {
    const [sortBy, setSortBy] = useState<"mastery" | "name" | "attempts">("mastery")
    const sorted = [...concepts].sort((a, b) => {
        if (sortBy === "mastery") return a.mastery - b.mastery
        if (sortBy === "attempts") return b.attempts - a.attempts
        return a.name.localeCompare(b.name)
    })

    return (
        <Card>
            <CardHeader className="pb-2 flex flex-row items-center justify-between">
                <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-2">
                    <Target className="h-4 w-4" /> All Concepts ({concepts.length})
                </CardTitle>
                <Select value={sortBy} onValueChange={(v) => setSortBy(v as typeof sortBy)}>
                    <SelectTrigger className="w-32 h-7 text-xs">
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectItem value="mastery">By Mastery</SelectItem>
                        <SelectItem value="name">By Name</SelectItem>
                        <SelectItem value="attempts">By Attempts</SelectItem>
                    </SelectContent>
                </Select>
            </CardHeader>
            <CardContent>
                <div className="max-h-[400px] overflow-y-auto">
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead className="w-[200px]">Concept</TableHead>
                                <TableHead>Type</TableHead>
                                <TableHead>Difficulty</TableHead>
                                <TableHead>Mastery</TableHead>
                                <TableHead className="text-center">Trend</TableHead>
                                <TableHead className="text-right">Attempts</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {sorted.map((c) => (
                                <TableRow key={c.name}>
                                    <TableCell className="font-medium">{c.name}</TableCell>
                                    <TableCell>
                                        <Badge variant="outline" className="text-xs capitalize">{c.type}</Badge>
                                    </TableCell>
                                    <TableCell>
                                        <Badge variant="secondary" className="text-xs capitalize">{c.difficulty}</Badge>
                                    </TableCell>
                                    <TableCell>
                                        <div className="flex items-center gap-2 min-w-[120px]">
                                            <Progress value={c.mastery * 100} className="h-2 flex-1" />
                                            <span className="text-xs font-mono w-10 text-right">{Math.round(c.mastery * 100)}%</span>
                                        </div>
                                    </TableCell>
                                    <TableCell className="text-center">{trendIcon(c.trend)}</TableCell>
                                    <TableCell className="text-right font-mono">{c.attempts}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </div>
            </CardContent>
        </Card>
    )
}

function MentalMapTreemap({ data }: { data: MentalMap }) {
    if (!data.nodes.length) {
        return (
            <Card>
                <CardHeader className="pb-2">
                    <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-2">
                        <Brain className="h-4 w-4" /> Knowledge Map
                    </CardTitle>
                </CardHeader>
                <CardContent>
                    <p className="text-sm text-muted-foreground">No concept data available yet.</p>
                </CardContent>
            </Card>
        )
    }

    const treemapData = data.nodes.map((n) => ({
        name: n.label,
        size: Math.max(n.attempts, 1),
        mastery: n.mastery,
        fill: n.mastery >= 0.8 ? "#10b981" : n.mastery >= 0.5 ? "#f59e0b" : n.mastery > 0 ? "#ef4444" : "#a1a1aa",
    }))

    return (
        <Card>
            <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-2">
                    <Brain className="h-4 w-4" /> Knowledge Map
                </CardTitle>
            </CardHeader>
            <CardContent>
                <div className="h-[300px]">
                    <ResponsiveContainer width="100%" height="100%">
                        <Treemap
                            data={treemapData}
                            dataKey="size"
                            stroke="#fff"
                            // @ts-expect-error Recharts Treemap content prop accepts render functions at runtime
                            content={({ x, y, width, height, name, fill }: { x: number; y: number; width: number; height: number; name: string; fill: string }) => {
                                if (width < 30 || height < 20) return null
                                return (
                                    <g>
                                        <rect x={x} y={y} width={width} height={height} fill={fill} rx={4} opacity={0.85} />
                                        {width > 50 && height > 25 && (
                                            <text x={x + width / 2} y={y + height / 2} textAnchor="middle" dominantBaseline="central"
                                                className="fill-white text-[10px] font-medium" style={{ pointerEvents: "none" }}>
                                                {String(name).length > 15 ? String(name).slice(0, 13) + "..." : name}
                                            </text>
                                        )}
                                    </g>
                                )
                            }}
                        >
                            <RechartsTooltip
                                content={({ payload }) => {
                                    if (!payload?.length) return null
                                    const d = payload[0].payload
                                    return (
                                        <div className="bg-popover text-popover-foreground border rounded-md px-3 py-2 text-xs shadow-md">
                                            <p className="font-semibold">{d.name}</p>
                                            <p>Mastery: {Math.round(d.mastery * 100)}%</p>
                                        </div>
                                    )
                                }}
                            />
                        </Treemap>
                    </ResponsiveContainer>
                </div>
                <div className="flex items-center gap-4 mt-3 text-xs text-muted-foreground justify-center">
                    <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" /> Mastered</span>
                    <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-amber-500" /> Learning</span>
                    <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-red-500" /> Weak</span>
                    <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-zinc-400" /> Unseen</span>
                </div>
            </CardContent>
        </Card>
    )
}

// ─── Main Page ───────────────────────────────────

export default function AnalyticsPage() {
    const [documents, setDocuments] = useState<Doc[]>([])
    const [selectedDocId, setSelectedDocId] = useState<string>("")
    const [loading, setLoading] = useState(false)
    const [docsLoading, setDocsLoading] = useState(true)

    const [overview, setOverview] = useState<Overview | null>(null)
    const [concepts, setConcepts] = useState<Concept[]>([])
    const [suggestions, setSuggestions] = useState<Suggestion | null>(null)
    const [mentalMap, setMentalMap] = useState<MentalMap | null>(null)

    // Load documents on mount
    useEffect(() => {
        getUserDocuments().then((docs) => {
            setDocuments(docs)
            if (docs.length > 0) {
                setSelectedDocId(docs[0].id)
            }
            setDocsLoading(false)
        })
    }, [])

    // Load analytics when document changes
    const loadAnalytics = useCallback(async (docId: string) => {
        if (!docId) return
        setLoading(true)

        const [overviewRes, conceptsRes, suggestionsRes, mapRes] = await Promise.all([
            getMasteryOverview(docId),
            getMasteryConcepts(docId),
            getMasterySuggestions(docId),
            getMasteryMentalMap(docId),
        ])

        if (overviewRes.success !== false) setOverview(overviewRes)
        if (conceptsRes.concepts) setConcepts(conceptsRes.concepts)
        if (suggestionsRes.success !== false) setSuggestions(suggestionsRes)
        if (mapRes.success !== false) setMentalMap(mapRes)

        setLoading(false)
    }, [])

    useEffect(() => {
        if (selectedDocId) {
            loadAnalytics(selectedDocId)
        }
    }, [selectedDocId, loadAnalytics])

    if (docsLoading) {
        return (
            <div className="flex items-center justify-center min-h-[60vh]">
                <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
            </div>
        )
    }

    if (documents.length === 0) {
        return (
            <div className="container mx-auto max-w-5xl px-4 py-12 text-center">
                <Brain className="h-12 w-12 mx-auto text-muted-foreground mb-4" />
                <h2 className="text-xl font-semibold mb-2">No Documents Yet</h2>
                <p className="text-muted-foreground">Upload a document and take some exams to see your mastery analytics.</p>
            </div>
        )
    }

    return (
        <div className="min-h-full" style={{ background: "var(--ws-paper)" }}>
            <PageHeader
                eyebrow="analytics"
                title="Your progress"
                subtitle="How well you know each concept, from your exams, and where to go next"
                actions={<Select value={selectedDocId} onValueChange={setSelectedDocId}>
                    <SelectTrigger className="w-64">
                        <SelectValue placeholder="Select a document" />
                    </SelectTrigger>
                    <SelectContent>
                        {documents.map((doc) => (
                            <SelectItem key={doc.id} value={doc.id}>
                                {doc.title || doc.fileName || doc.id}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>} />
            <div className="container mx-auto max-w-6xl px-4 py-6 space-y-6">

            {loading ? (
                <div className="flex items-center justify-center min-h-[40vh]">
                    <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
                </div>
            ) : (
                <Tabs defaultValue="overview" className="space-y-4">
                    <TabsList>
                        <TabsTrigger value="overview">Overview</TabsTrigger>
                        <TabsTrigger value="concepts">Concepts</TabsTrigger>
                        <TabsTrigger value="map">Knowledge Map</TabsTrigger>
                    </TabsList>

                    <TabsContent value="overview" className="space-y-4">
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                            {overview && <MasteryOverview data={overview} />}
                            {suggestions && <StudySuggestions data={suggestions} />}
                        </div>
                    </TabsContent>

                    <TabsContent value="concepts">
                        <ConceptTable concepts={concepts} />
                    </TabsContent>

                    <TabsContent value="map">
                        {mentalMap && <MentalMapTreemap data={mentalMap} />}
                    </TabsContent>
                </Tabs>
            )}
            </div>
        </div>
    )
}
