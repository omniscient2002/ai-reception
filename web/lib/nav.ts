import {
  BarChart3,
  BookOpen,
  CalendarDays,
  CreditCard,
  Headset,
  Inbox,
  LayoutDashboard,
  Phone,
  PhoneCall,
  Plug,
  Settings,
  UserPlus,
  Users,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  title: string;
  href: string;
  icon: LucideIcon;
  shortcut?: string;
}

export interface NavSection {
  label?: string;
  items: NavItem[];
}

export const primaryNav: NavSection[] = [
  {
    items: [
      { title: "Overview", href: "/", icon: LayoutDashboard, shortcut: "G O" },
      { title: "Calls", href: "/calls", icon: PhoneCall, shortcut: "G C" },
      { title: "Inbox", href: "/inbox", icon: Inbox, shortcut: "G I" },
      { title: "Customers", href: "/customers", icon: Users },
      { title: "Appointments", href: "/appointments", icon: CalendarDays, shortcut: "G A" },
    ],
  },
  {
    label: "AI receptionist",
    items: [
      { title: "Receptionist", href: "/receptionist", icon: Headset, shortcut: "G R" },
      { title: "Knowledge", href: "/knowledge", icon: BookOpen },
      { title: "Automations", href: "/automations", icon: Workflow },
      { title: "Analytics", href: "/analytics", icon: BarChart3 },
    ],
  },
];

export const secondaryNav: NavSection[] = [
  {
    label: "Workspace",
    items: [
      { title: "Integrations", href: "/integrations", icon: Plug },
      { title: "Phone numbers", href: "/phone-numbers", icon: Phone },
      { title: "Team", href: "/team", icon: UserPlus },
      { title: "Billing", href: "/billing", icon: CreditCard },
      { title: "Settings", href: "/settings", icon: Settings },
    ],
  },
];
