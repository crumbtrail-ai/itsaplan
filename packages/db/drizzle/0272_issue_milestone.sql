ALTER TABLE "issue" ADD COLUMN "is_milestone" boolean DEFAULT false NOT NULL;--> statement-breakpoint
DROP INDEX "issue_description_trgm_idx";
