import { Dialog } from '@angular/cdk/dialog';
import { ChangeDetectionStrategy, Component, ElementRef, OnInit, computed, inject, signal } from '@angular/core';
import { Party, PartyKind, SameBusiness } from '../../models/party';
import { PartiesService } from '../../parties.service';
import { Badge } from '../../shared/badge';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { EmptyState } from '../../shared/empty-state';
import { Money } from '../../shared/money';
import { MergeParty, MergePartyData } from './merge-party';
import { MergeReview, MergeReviewData } from './merge-review';
import { RenameParty, RenamePartyData } from './rename-party';

const KIND_LABEL: Record<PartyKind, string> = {
  self: 'You',
  person: 'Person',
  merchant: 'Payee',
  institution: 'Institution',
};

// The list shows this many at a time; hundreds of payees are reached through the search.
const PAGE = 25;

type KindFilter = PartyKind | 'all';

// Everyone money went to or came from, as the importer grouped them. A payee that is really a person is merged
// into that person here. Your own party is not listed: it is not renamed or merged.
@Component({
  selector: 'app-people',
  imports: [Badge, EmptyState, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './people.scss',
  templateUrl: './people.html',
})
export class People implements OnInit {
  protected readonly svc = inject(PartiesService);
  private readonly dialogs = inject(Dialog);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly kind = signal<KindFilter>('all');
  protected readonly query = signal('');
  protected readonly limit = signal(PAGE);

  private readonly others = computed(() => this.svc.parties().filter((p) => p.kind !== 'self'));
  protected readonly total = computed(() => this.others().length);
  // Only the kinds that exist are offered.
  protected readonly kinds = computed(() => {
    const present = new Set(this.others().map((p) => p.kind));
    return (['person', 'merchant', 'institution'] as const).filter((k) => present.has(k));
  });
  protected readonly visible = computed(() => {
    const q = this.query().trim().toLowerCase();
    const k = this.kind();
    return this.others().filter((p) => (k === 'all' || p.kind === k) && p.name.toLowerCase().includes(q));
  });
  protected readonly shown = computed(() => this.visible().slice(0, this.limit()));

  ngOnInit() {
    this.svc.load();
    this.svc.loadOffers();
  }

  protected label(kind: PartyKind): string {
    return KIND_LABEL[kind];
  }

  protected plural(kind: PartyKind): string {
    return kind === 'person' ? 'People' : kind === 'merchant' ? 'Payees' : 'Institutions';
  }

  protected setKind(e: Event) {
    this.kind.set((e.target as HTMLSelectElement).value as KindFilter);
    this.limit.set(PAGE);
  }

  protected search(e: Event) {
    this.query.set((e.target as HTMLInputElement).value);
    this.limit.set(PAGE);
  }

  protected more() {
    this.limit.update((n) => n + PAGE);
  }

  protected rename(p: Party) {
    const data: RenamePartyData = { party: p };
    this.dialogs.open<boolean>(RenameParty, this.options(data, p.id));
  }

  protected merge(p: Party) {
    // A person is only merged into another person; anyone else may be merged into any party but you.
    const candidates = this.others().filter((c) => c.id !== p.id && (p.kind !== 'person' || c.kind === 'person'));
    const data: MergePartyData = {
      party: p,
      candidates,
      noTarget: 'There is no other person to merge into. Add the person from a transaction first.',
      kindLabel: (k) => KIND_LABEL[k],
      opener: this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${p.id}"]`) ?? undefined,
    };
    this.dialogs.open<boolean>(MergeParty, this.options(data, p.id));
  }

  protected review(o: SameBusiness, opener: HTMLElement) {
    const data: MergeReviewData = {
      source: o.source,
      target: o.target,
      title: `“${o.source.name}” and “${o.target.name}” may be one business`,
      why: `Both are old payees of ${o.business_name}.`,
      kindLabel: (k) => KIND_LABEL[k],
    };
    this.dialogs.open(MergeReview, { ...FRAME_CONFIG, data, restoreFocus: opener });
  }

  private options(data: object, id: number) {
    const opener = this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${id}"]`);
    return {
      data,
      panelClass: 'ft-dialog',
      backdropClass: 'ft-dialog-backdrop',
      ariaLabelledBy: 'party-dialog-title',
      restoreFocus: opener ?? true,
    };
  }
}
