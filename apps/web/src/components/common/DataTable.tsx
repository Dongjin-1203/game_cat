"use client";

/**
 * 용도: 열 정의로 그리는 데이터 표(빈 상태 포함). shadcn/ui Table 위에 만든다.
 * 사용 예:
 *     <DataTable caption="내 경기 목록" columns={[{ key: "name", header: "이름" }]} rows={rows} rowKey={(r) => r.id} />
 */
import type { ReactNode } from "react";

import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";

export interface DataTableColumn<Row> {
  key: Extract<keyof Row, string>;
  header: string;
  /** 고정 너비(px). 없으면 남은 너비를 나눠 쓴다. */
  width?: number;
  /** 셀 표시. 없으면 row[key]를 문자열로 보여 준다. */
  render?: (row: Row) => ReactNode;
}

export interface DataTableProps<Row> {
  columns: DataTableColumn<Row>[];
  rows: Row[];
  rowKey: (row: Row) => string | number;
  /** 화면 읽기 프로그램용 표 이름. 화면에는 숨긴다. */
  caption: string;
  emptyMessage?: string;
  /** 행 강조(예: 리더보드 내 행). */
  rowClassName?: (row: Row) => string | undefined;
}

export function DataTable<Row>({ columns, rows, rowKey, caption, emptyMessage = "표시할 데이터가 없어요", rowClassName }: DataTableProps<Row>) {
  return (
    <Table>
      <TableCaption className="sr-only">{caption}</TableCaption>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          {columns.map((column) => (
            <TableHead key={column.key} scope="col" style={column.width ? { width: column.width } : undefined}>
              {column.header}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.length === 0 ? (
          <TableRow className="hover:bg-transparent">
            <TableCell colSpan={columns.length} className="py-10 text-center text-muted-foreground">
              {emptyMessage}
            </TableCell>
          </TableRow>
        ) : (
          rows.map((row) => (
            <TableRow key={rowKey(row)} className={rowClassName?.(row)}>
              {columns.map((column, index) => (
                <TableCell key={column.key} className={cn(index === 0 && "text-label-1")}>
                  {column.render ? column.render(row) : String(row[column.key] ?? "")}
                </TableCell>
              ))}
            </TableRow>
          ))
        )}
      </TableBody>
    </Table>
  );
}
