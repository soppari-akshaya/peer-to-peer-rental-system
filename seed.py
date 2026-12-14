from datetime import datetime, timedelta
from flask import has_app_context, current_app
from extensions import db
from users.models import User
from items.models import Category, Item, ItemImage, Review
from chat.models import Conversation, Message


def seed_database_in_context():
    """Idempotently seed categories, demo Indian users, 28 Hyderabad/INR items, and demo reviews inside an active app context."""
    with current_app.app_context():
        print("Ensuring database tables exist...")
        db.create_all()

        # 1. Seed 11 Categories
        categories_data = [
            {
                "name": "Electronics",
                "slug": "electronics",
                "icon": "bi-laptop",
                "description": "Laptops, monitors, projectors, speakers, and gaming consoles.",
                "image_url": "https://images.unsplash.com/photo-1550009158-9ebf69173e03?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Furniture",
                "slug": "furniture",
                "icon": "bi-lamp",
                "description": "Ergonomic office chairs, study tables, sofa sets, and folding beds.",
                "image_url": "https://images.unsplash.com/photo-1555041469-a586c61ea9bc?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Vehicles",
                "slug": "vehicles",
                "icon": "bi-car-front",
                "description": "Bicycles, scooters, Royal Enfield motorcycles, and self-drive cars.",
                "image_url": "https://images.unsplash.com/photo-1558981403-c5f9899a28bc?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Tools",
                "slug": "tools",
                "icon": "bi-tools",
                "description": "Drilling machines, electric tool kits, and folding ladders.",
                "image_url": "https://images.unsplash.com/photo-1581783342308-f792dbdd27c5?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Sports Equipment",
                "slug": "sports-equipment",
                "icon": "bi-bicycle",
                "description": "Cricket kits, badminton racket sets, footballs, and camping gear.",
                "image_url": "https://images.unsplash.com/photo-1531415074968-036ba1b575da?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Books",
                "slug": "books",
                "icon": "bi-book",
                "description": "GATE, UPSC, and competitive examination preparation book sets.",
                "image_url": "https://images.unsplash.com/photo-1497633762265-9d179a990aa6?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Home Appliances",
                "slug": "home-appliances",
                "icon": "bi-plug",
                "description": "Air purifiers, coolers, vacuum cleaners, and home utilities.",
                "image_url": "https://images.unsplash.com/photo-1585338107529-13afc5f02586?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Cameras & Photography",
                "slug": "cameras-photography",
                "icon": "bi-camera",
                "description": "DSLR cameras, mirrorless kits, drones, and action cameras.",
                "image_url": "https://images.unsplash.com/photo-1516035069371-29a1b244cc32?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Musical Instruments",
                "slug": "musical-instruments",
                "icon": "bi-music-note-beamed",
                "description": "Acoustic guitars, keyboards, studio mics, and audio interfaces.",
                "image_url": "https://images.unsplash.com/photo-1511379938547-c1f69419868d?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Party and Event Equipment",
                "slug": "party-event-equipment",
                "icon": "bi-stars",
                "description": "PA sound systems, DJ lights, canopy tents, and event furniture.",
                "image_url": "https://images.unsplash.com/photo-1492684223066-81342ee5ff30?auto=format&fit=crop&w=600&q=80"
            },
            {
                "name": "Other",
                "slug": "other",
                "icon": "bi-grid",
                "description": "Travel gear, hobby accessories, and community essentials.",
                "image_url": "https://images.unsplash.com/photo-1584438784894-089d6a62b8fa?auto=format&fit=crop&w=600&q=80"
            }
        ]

        category_map = {}
        for cdata in categories_data:
            cat = Category.query.filter_by(slug=cdata["slug"]).first()
            if not cat:
                cat = Category(**cdata)
                db.session.add(cat)
                db.session.flush()
            else:
                cat.name = cdata["name"]
                cat.icon = cdata["icon"]
                cat.image_url = cdata["image_url"]
                cat.description = cdata["description"]
            category_map[cdata["slug"]] = cat

        # 2. Seed Indian Owners & Renters (safely migrating legacy demo accounts if present)
        users_data = [
            {
                "legacy_email": "marcus.owner@rentease.com",
                "username": "Akash Reddy",
                "email": "akash.reddy@rentease.in",
                "phone_number": "+91 98480 11223",
                "role": "owner",
                "location": "Madhapur, Hyderabad - 500081",
                "bio": "IT consultant in Madhapur sharing laptops, monitors, speakers, and gaming consoles.",
                "is_verified": True
            },
            {
                "legacy_email": "elena.gear@rentease.com",
                "username": "Priya Sharma",
                "email": "priya.sharma@rentease.in",
                "phone_number": "+91 98490 22334",
                "role": "owner",
                "location": "Gachibowli, Hyderabad - 500032",
                "bio": "Commercial photographer in Gachibowli offering DSLR kits, drones, and self-drive cars.",
                "is_verified": True
            },
            {
                "legacy_email": "david.chen@rentease.com",
                "username": "Rahul Varma",
                "email": "rahul.varma@rentease.in",
                "phone_number": "+91 99890 33445",
                "role": "owner",
                "location": "Kondapur, Hyderabad - 500084",
                "bio": "Automobile and outdoor gear enthusiast lending bikes, scooters, tools, and sports kits.",
                "is_verified": True
            },
            {
                "legacy_email": "priya.rentals@rentease.com",
                "username": "Sneha Reddy",
                "email": "sneha.reddy@rentease.in",
                "phone_number": "+91 97010 44556",
                "role": "owner",
                "location": "Jubilee Hills, Hyderabad - 500033",
                "bio": "Interior designer providing ergonomic WFH furniture, home appliances, and study setups.",
                "is_verified": True
            },
            {
                "legacy_email": "alex.renter@rentease.com",
                "username": "Sai Kiran",
                "email": "sai.kiran@rentease.in",
                "phone_number": "+91 90001 55667",
                "role": "renter",
                "location": "Madhapur, Hyderabad - 500081",
                "bio": "Software engineer in Madhapur who rents cameras, laptops, and weekend travel gear.",
                "is_verified": True
            },
            {
                "username": "Ananya Rao",
                "email": "ananya.rao@rentease.in",
                "phone_number": "+91 91210 66778",
                "role": "renter",
                "location": "Kukatpally, Hyderabad - 500072",
                "bio": "Postgraduate student renting projectors, textbooks, and electronics for projects.",
                "is_verified": True
            },
            {
                "username": "Arjun Kumar",
                "email": "arjun.kumar@rentease.in",
                "phone_number": "+91 98850 77889",
                "role": "owner",
                "location": "Secunderabad, Hyderabad - 500003",
                "bio": "Motorcyclist and book collector lending Royal Enfield bikes and exam prep sets.",
                "is_verified": True
            },
            {
                "username": "Kavya Nair",
                "email": "kavya.nair@rentease.in",
                "phone_number": "+91 96660 88990",
                "role": "renter",
                "location": "Hitech City, Hyderabad - 500081",
                "bio": "Product manager in Hitech City renting WFH setups and camera equipment.",
                "is_verified": True
            },
            {
                "username": "Rohit Sharma",
                "email": "rohit.sharma@rentease.in",
                "phone_number": "+91 98660 99001",
                "role": "owner",
                "location": "Indiranagar, Bengaluru - 560038",
                "bio": "Tech and audio collector across Bengaluru & Chennai sharing drones and instruments.",
                "is_verified": True
            },
            {
                "username": "Divya Patel",
                "email": "divya.patel@rentease.in",
                "phone_number": "+91 95500 10203",
                "role": "owner",
                "location": "Banjara Hills, Hyderabad - 500034",
                "bio": "Event planner offering party audio, projectors, and home furnishings.",
                "is_verified": True
            },
            {
                "username": "Sandeep Goud",
                "email": "sandeep.goud@rentease.in",
                "phone_number": "+91 94400 20304",
                "role": "renter",
                "location": "Miyapur, Hyderabad - 500049",
                "bio": "Badminton player and DIY homeowner in Miyapur.",
                "is_verified": True
            },
            {
                "username": "Harika Reddy",
                "email": "harika.reddy@rentease.in",
                "phone_number": "+91 93910 30405",
                "role": "renter",
                "location": "Begumpet, Hyderabad - 500016",
                "bio": "Architect renting furniture and presentation equipment in Hyderabad.",
                "is_verified": True
            }
        ]

        user_map = {}
        for udata in users_data:
            user = User.query.filter_by(email=udata["email"]).first()
            if not user and udata.get("legacy_email"):
                user = User.query.filter_by(email=udata["legacy_email"]).first()

            if not user:
                user = User(
                    username=udata["username"],
                    email=udata["email"],
                    phone_number=udata["phone_number"],
                    role=udata["role"],
                    location=udata["location"],
                    bio=udata["bio"],
                    is_active=True,
                    is_verified=udata["is_verified"]
                )
                user.set_password("RentalPass123!")
                db.session.add(user)
                db.session.flush()
            else:
                # Safely update demo user profile without touching real user accounts
                user.username = udata["username"]
                user.email = udata["email"]
                user.phone_number = udata["phone_number"]
                user.location = udata["location"]
                user.bio = udata["bio"]
                user.is_verified = udata["is_verified"]

            user_map[udata["email"]] = user

        db.session.commit()

        # 3. 28 Realistic Indian Rental Items (mostly Hyderabad + secondary Indian cities)
        # legacy_title maps old English/US seed titles in-place so existing bookings stay valid
        items_data = [
            # ELECTRONICS
            {
                "legacy_title": 'Apple MacBook Pro 16" (M2 Max, 32GB RAM)',
                "title": "HP Pavilion 15 Laptop (i7, 16GB RAM, 512GB SSD)",
                "category_slug": "electronics",
                "owner_email": "akash.reddy@rentease.in",
                "brand": "HP",
                "condition": "Like New",
                "daily_price": 500.0,
                "weekly_price": 2800.0,
                "monthly_price": 9500.0,
                "security_deposit": 5000.0,
                "location": "Madhapur, Hyderabad - 500081",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 2,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?auto=format&fit=crop&w=800&q=80",
                "description": "Fast HP Pavilion 15 laptop ideal for software development, college projects, remote work, and presentations. Includes original 65W charger and laptop sleeve.",
                "specifications": "Intel Core i7 12th Gen Processor\n16GB DDR4 RAM & 512GB NVMe SSD\n15.6-inch FHD Anti-Glare IPS Display\nWindows 11 Pro & MS Office ready",
                "demo_review": ("The laptop was in excellent condition. The owner was very helpful and the pickup process was smooth.", "sai.kiran@rentease.in", "Madhapur")
            },
            {
                "legacy_title": "Sony Alpha A7 IV Mirrorless Camera + 24-70mm GM Lens",
                "title": "DSLR Camera (Sony Alpha A7 IV + 24-70mm Lens)",
                "category_slug": "cameras-photography",
                "owner_email": "priya.sharma@rentease.in",
                "brand": "Sony",
                "condition": "Like New",
                "daily_price": 800.0,
                "weekly_price": 4500.0,
                "monthly_price": 15000.0,
                "security_deposit": 8000.0,
                "location": "Gachibowli, Hyderabad - 500032",
                "city": "Hyderabad, Telangana",
                "rating": 5.0,
                "review_count": 2,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1516035069371-29a1b244cc32?auto=format&fit=crop&w=800&q=80",
                "description": "Professional full-frame DSLR/mirrorless camera kit with 24-70mm f/2.8 lens, dual batteries, charger, and 128GB SD card. Great for weddings, events, and weekend photoshoots.",
                "specifications": "33MP Full-Frame Sensor\n4K 60fps 10-bit Video Recording\n24-70mm f/2.8 Zoom Lens\nIncludes 2 Batteries, Charger & Carry Bag",
                "demo_review": ("Booked the DSLR camera for a weekend photoshoot. Great experience and reasonable pricing.", "priya.sharma@rentease.in", "Gachibowli")
            },
            {
                "legacy_title": "Anker Nebula Capsule 3 Laser Portable Projector",
                "title": "Epson Full HD Home & Office Projector (3600 Lumens)",
                "category_slug": "electronics",
                "owner_email": "akash.reddy@rentease.in",
                "brand": "Epson",
                "condition": "Like New",
                "daily_price": 600.0,
                "weekly_price": 3400.0,
                "monthly_price": 11000.0,
                "security_deposit": 4000.0,
                "location": "Kukatpally, Hyderabad - 500072",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1517604931442-7e0c8ed2963c?auto=format&fit=crop&w=800&q=80",
                "description": "Bright 1080p Full HD projector suitable for college seminars, IPL match screenings, office pitch meetings, and home cinema setups. Includes HDMI cable and remote.",
                "specifications": "1080p Full HD Resolution\n3600 ANSI Lumens Brightness\nHDMI, USB, and Wireless Screen Mirroring\nUp to 150-inch projection screen size",
                "demo_review": ("Rented a projector for a college presentation. Everything worked perfectly.", "ananya.rao@rentease.in", "Kukatpally")
            },
            {
                "legacy_title": "Sony PlayStation 5 Disc Edition + 2 DualSense Controllers",
                "title": "Sony PlayStation 5 Gaming Console + 2 Controllers",
                "category_slug": "electronics",
                "owner_email": "divya.patel@rentease.in",
                "brand": "Sony PlayStation",
                "condition": "Like New",
                "daily_price": 500.0,
                "weekly_price": 2800.0,
                "monthly_price": 9000.0,
                "security_deposit": 5000.0,
                "location": "Banjara Hills, Hyderabad - 500034",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1606813907291-d86efa9b94db?auto=format&fit=crop&w=800&q=80",
                "description": "PS5 Disc Edition with 2 DualSense controllers and popular games (EA FC, Spider-Man 2, GTA V). Perfect for house parties and weekend gaming sessions.",
                "specifications": "825GB Ultra-High Speed SSD\n4K 120Hz HDMI 2.1 Output\n2 Original Wireless DualSense Controllers\nCharging Dock Included",
                "demo_review": ("The owner was friendly and returned my security deposit promptly.", "kavya.nair@rentease.in", "Hitech City")
            },
            {
                "legacy_title": "JBL PartyBox 310 Portable Bluetooth Party Speaker",
                "title": "JBL Flip & Party Bluetooth Speaker (240W)",
                "category_slug": "electronics",
                "owner_email": "akash.reddy@rentease.in",
                "brand": "JBL",
                "condition": "Good",
                "daily_price": 200.0,
                "weekly_price": 1100.0,
                "monthly_price": 3500.0,
                "security_deposit": 1500.0,
                "location": "Kondapur, Hyderabad - 500084",
                "city": "Hyderabad, Telangana",
                "rating": 4.8,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1545454675-3531b543be5d?auto=format&fit=crop&w=800&q=80",
                "description": "High-clarity portable Bluetooth speaker with deep bass and 12-hour battery backup. Ideal for terrace gatherings, birthdays, and small events.",
                "specifications": "240W Output with Bass Boost\nBluetooth 5.1 & AUX Input\n12-Hour Rechargeable Battery\nSplashproof Portable Body",
                "demo_review": ("Great sound quality for our birthday get-together in Kondapur.", "rahul.varma@rentease.in", "Kondapur")
            },
            {
                "title": "Dell UltraSharp 27-inch 4K USB-C Monitor",
                "category_slug": "electronics",
                "owner_email": "akash.reddy@rentease.in",
                "brand": "Dell",
                "condition": "Like New",
                "daily_price": 250.0,
                "weekly_price": 1400.0,
                "monthly_price": 4500.0,
                "security_deposit": 2500.0,
                "location": "Hitech City, Hyderabad - 500081",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1527443224154-c4a3942d3acf?auto=format&fit=crop&w=800&q=80",
                "description": "27-inch 4K IPS Dell monitor with USB-C 90W power delivery, height-adjustable stand, and crisp color accuracy for WFH sprints and design work.",
                "specifications": "27-inch 4K UHD (3840x2160) IPS Panel\nUSB-C Hub with 90W Laptop Charging\nHDMI & DisplayPort Inputs\nHeight, Tilt & Pivot Adjustable Stand",
                "demo_review": ("Super crisp display for my remote sprint in Hitech City. Smooth pickup!", "kavya.nair@rentease.in", "Hitech City")
            },

            # FURNITURE
            {
                "legacy_title": "Herman Miller Aeron Ergonomic Chair (Size B)",
                "title": "Ergonomic Mesh Office Chair with Lumbar Support",
                "category_slug": "furniture",
                "owner_email": "sneha.reddy@rentease.in",
                "brand": "Featherlite",
                "condition": "Like New",
                "daily_price": 150.0,
                "weekly_price": 800.0,
                "monthly_price": 2200.0,
                "security_deposit": 1500.0,
                "location": "Jubilee Hills, Hyderabad - 500033",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1580481077195-c3a82145d875?auto=format&fit=crop&w=800&q=80",
                "description": "Breathable high-back mesh ergonomic office chair with adjustable lumbar support, armrests, and smooth swivel wheels. Comfortable for long IT workdays.",
                "specifications": "Breathable Korean Mesh Backrest\nAdjustable Lumbar & 2D Armrests\nClass-4 Hydraulic Height Adjustment\nHeavy-Duty Metal Base",
                "demo_review": ("Very comfortable for 9-hour coding days. Clean and well maintained.", "sai.kiran@rentease.in", "Madhapur")
            },
            {
                "legacy_title": 'Jarvis Bamboo Electric Standing Desk (60" x 30")',
                "title": "Solid Wood WFH Study Table with Drawer",
                "category_slug": "furniture",
                "owner_email": "sneha.reddy@rentease.in",
                "brand": "Urban Ladder",
                "condition": "Good",
                "daily_price": 200.0,
                "weekly_price": 1000.0,
                "monthly_price": 2800.0,
                "security_deposit": 2000.0,
                "location": "Ameerpet, Hyderabad - 500016",
                "city": "Hyderabad, Telangana",
                "rating": 4.8,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1518455027359-f3f8164ba6bd?auto=format&fit=crop&w=800&q=80",
                "description": "Spacious 4ft x 2ft engineered/solid wood study table with side storage drawer and cable grommet. Great for exam prep or temporary home office.",
                "specifications": "Dimensions: 120cm x 60cm x 75cm\nIntegrated Storage Drawer\nScratch-resistant Matte Top\nSturdy Powder-Coated Frame",
                "demo_review": ("Sturdy study table, zero wobbling. Worth renting for a month.", "ananya.rao@rentease.in", "Kukatpally")
            },
            {
                "legacy_title": "Mid-Century Modern 3-Seater Velvet Sofa",
                "title": "Modern 5-Seater Fabric Sofa Set",
                "category_slug": "furniture",
                "owner_email": "sneha.reddy@rentease.in",
                "brand": "Pepperfry",
                "condition": "Like New",
                "daily_price": 500.0,
                "weekly_price": 2800.0,
                "monthly_price": 7500.0,
                "security_deposit": 5000.0,
                "location": "Begumpet, Hyderabad - 500016",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1555041469-a586c61ea9bc?auto=format&fit=crop&w=800&q=80",
                "description": "Plush 5-seater fabric sofa set ideal for furnished flat setups, family functions, or film/ad shoots in Hyderabad.",
                "specifications": "3+1+1 / L-Shape Modular Configuration\nHigh-density Comfort Foam Cushions\nWashable Cushion Covers\nSolid Teak Wood Legs",
                "demo_review": ("Spotless upholstery and quick coordination from Begumpet.", "harika.reddy@rentease.in", "Begumpet")
            },
            {
                "title": "Portable Steel Folding Bed with 4-inch Mattress",
                "category_slug": "furniture",
                "owner_email": "sneha.reddy@rentease.in",
                "brand": "Wakefit",
                "condition": "Like New",
                "daily_price": 250.0,
                "weekly_price": 1400.0,
                "monthly_price": 3800.0,
                "security_deposit": 2000.0,
                "location": "Manikonda, Hyderabad - 500089",
                "city": "Hyderabad, Telangana",
                "rating": 4.8,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1505693416388-ac5ce068fe85?auto=format&fit=crop&w=800&q=80",
                "description": "Heavy-duty foldable guest bed with memory foam mattress. Easy to fold and store when hosting relatives or guests.",
                "specifications": "Size: 6ft x 3ft Single Bed\n4-inch Orthopedic Foam Mattress\nLockable Folding Wheels\n150 kg Load Capacity",
                "demo_review": ("Very handy when guests visited for a week in Manikonda.", "sandeep.goud@rentease.in", "Miyapur")
            },

            # VEHICLES
            {
                "legacy_title": "Trek Domane AL 3 Disc Endurance Road Bike",
                "title": "Firefox 21-Speed Geared City & Trail Bicycle",
                "category_slug": "vehicles",
                "owner_email": "rahul.varma@rentease.in",
                "brand": "Firefox",
                "condition": "Like New",
                "daily_price": 150.0,
                "weekly_price": 850.0,
                "monthly_price": 2500.0,
                "security_deposit": 1500.0,
                "location": "Nallagandla, Hyderabad - 500019",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1485965120184-e220f721d03e?auto=format&fit=crop&w=800&q=80",
                "description": "Lightweight alloy frame 21-gear bicycle with front suspension and disc brakes. Includes helmet and combination lock for morning rides around Gachibowli & Necklace Road.",
                "specifications": "Shimano 21-Speed Gear System\nDual Mechanical Disc Brakes\n27.5-inch Double-Wall Alloy Wheels\nIncludes Helmet & Cycle Lock",
                "demo_review": ("Smooth gears and brakes. Enjoyed morning rides near Nallagandla lake.", "sai.kiran@rentease.in", "Madhapur")
            },
            {
                "legacy_title": "Segway Ninebot Max G30P Electric Kick Scooter",
                "title": "Honda Activa / Ather Electric Scooter",
                "category_slug": "vehicles",
                "owner_email": "rahul.varma@rentease.in",
                "brand": "Honda / Ather",
                "condition": "Like New",
                "daily_price": 400.0,
                "weekly_price": 2200.0,
                "monthly_price": 6500.0,
                "security_deposit": 3000.0,
                "location": "Kondapur, Hyderabad - 500084",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1558981403-c5f9899a28bc?auto=format&fit=crop&w=800&q=80",
                "description": "Well-maintained daily commuter scooter ideal for navigating Hyderabad traffic across Kondapur, Madhapur, and Hitech City. Includes two ISI-certified helmets.",
                "specifications": "Valid RC, Insurance & PUC Papers Included\n2 ISI Helmets Provided\nUnder-seat Storage & USB Phone Charger\nValid Driving Licence Required",
                "demo_review": ("The scooter was well maintained and the booking process was easy.", "rahul.varma@rentease.in", "Kondapur")
            },
            {
                "title": "Royal Enfield Classic 350 Motorcycle (BS6)",
                "category_slug": "vehicles",
                "owner_email": "arjun.kumar@rentease.in",
                "brand": "Royal Enfield",
                "condition": "Like New",
                "daily_price": 800.0,
                "weekly_price": 4800.0,
                "monthly_price": 15000.0,
                "security_deposit": 5000.0,
                "location": "Secunderabad, Hyderabad - 500003",
                "city": "Hyderabad, Telangana",
                "rating": 5.0,
                "review_count": 1,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1558981806-ec527fa84c39?auto=format&fit=crop&w=800&q=80",
                "description": "Iconic Royal Enfield Classic 350 Dual-Channel ABS motorcycle, freshly serviced for highway rides to Ananthagiri Hills, Srisailam, or Warangal.",
                "specifications": "349cc Single-Cylinder J-Series Engine\nDual-Channel ABS Disc Brakes\nMobile Mount & 2 Helmets Included\nOriginal RC & Comprehensive Insurance",
                "demo_review": ("Took this Classic 350 to Ananthagiri Hills—super smooth engine and clean bike!", "sandeep.goud@rentease.in", "Miyapur")
            },
            {
                "legacy_title": "Tesla Model 3 Long Range (Dual Motor AWD)",
                "title": "Hyundai Creta SX Automatic Self-Drive Car",
                "category_slug": "vehicles",
                "owner_email": "priya.sharma@rentease.in",
                "brand": "Hyundai",
                "condition": "Like New",
                "daily_price": 1800.0,
                "weekly_price": 11000.0,
                "monthly_price": 35000.0,
                "security_deposit": 10000.0,
                "location": "Financial District, Hyderabad - 500032",
                "city": "Hyderabad, Telangana",
                "rating": 5.0,
                "review_count": 1,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1549317661-bd82d8be2861?auto=format&fit=crop&w=800&q=80",
                "description": "Spacious 5-seater Hyundai Creta Automatic SUV with Apple CarPlay, Android Auto, panoramic sunroof, and FASTag enabled for effortless city and outstation drives.",
                "specifications": "1.5L Petrol Automatic Transmission\n10.25-inch Touchscreen + Reverse Camera\nFASTag Active & All-India Permit\nValid Driving Licence & Aadhaar/PAN Required",
                "demo_review": ("Clean interior, chilled AC, and hassle-free handover near Financial District.", "kavya.nair@rentease.in", "Hitech City")
            },

            # TOOLS
            {
                "legacy_title": "DeWalt 20V MAX Cordless Drill & Impact Driver Combo Kit",
                "title": "Bosch Impact Drilling Machine (550W) + Masonry Bits",
                "category_slug": "tools",
                "owner_email": "rahul.varma@rentease.in",
                "brand": "Bosch",
                "condition": "Good",
                "daily_price": 200.0,
                "weekly_price": 1000.0,
                "monthly_price": 3000.0,
                "security_deposit": 1000.0,
                "location": "Dilsukhnagar, Hyderabad - 500060",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1504148455328-c376907d081c?auto=format&fit=crop&w=800&q=80",
                "description": "Heavy-duty Bosch hammer/impact drill machine for concrete walls, wood, and metal fixtures. Comes with 12 drill bits, wall plugs, and carry case.",
                "specifications": "550W Copper Motor with Variable Speed\nForward & Reverse Rotation\n13mm Keyed Chuck + Auxiliary Handle\nIncludes Concrete, Wood & Metal Bits",
                "demo_review": ("Saved ₹4,000 by renting this drill for weekend wall mounting work.", "sandeep.goud@rentease.in", "Miyapur")
            },
            {
                "title": "Stanley 108-Piece Electric & Hand Tool Kit",
                "category_slug": "tools",
                "owner_email": "rahul.varma@rentease.in",
                "brand": "Stanley",
                "condition": "Like New",
                "daily_price": 300.0,
                "weekly_price": 1600.0,
                "monthly_price": 4500.0,
                "security_deposit": 1500.0,
                "location": "LB Nagar, Hyderabad - 500074",
                "city": "Hyderabad, Telangana",
                "rating": 4.8,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1530124566582-a618bc2615dc?auto=format&fit=crop&w=800&q=80",
                "description": "Complete household and automotive repair kit with cordless screwdriver, socket wrenches, pliers, multimeter, and spanners in a compact suitcase.",
                "specifications": "108 Assorted Sockets, Spanners & Screwdrivers\nCordless Rechargeable Screwdriver\nDigital Voltage Tester & Measuring Tape\nMolded Hard Carry Case",
                "demo_review": ("Every wrench and bit we needed for furniture assembly was in this box!", "harika.reddy@rentease.in", "Begumpet")
            },
            {
                "legacy_title": "Little Giant Multi-Position 22-Foot Aluminum Ladder",
                "title": "16-Foot Foldable Aluminum Step & Extension Ladder",
                "category_slug": "tools",
                "owner_email": "rahul.varma@rentease.in",
                "brand": "Bathla",
                "condition": "Good",
                "daily_price": 100.0,
                "weekly_price": 550.0,
                "monthly_price": 1600.0,
                "security_deposit": 800.0,
                "location": "Uppal, Hyderabad - 500039",
                "city": "Hyderabad, Telangana",
                "rating": 4.7,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1581783342308-f792dbdd27c5?auto=format&fit=crop&w=800&q=80",
                "description": "Lightweight foldable aluminum ladder extending up to 16ft for home painting, ceiling lights, AC servicing, and exterior cleaning.",
                "specifications": "Max Height: 16 Feet (A-Frame & Straight Mode)\n150 kg Load Rating\nAnti-Skid Rubber Shoes\nFolds compactly to fit car boot",
                "demo_review": ("Very sturdy ladder and easy to fit inside a hatchback car.", "sandeep.goud@rentease.in", "Miyapur")
            },

            # SPORTS EQUIPMENT
            {
                "legacy_title": "Complete Professional Cricket Match Kit + Kashmir Willow Bat",
                "title": "SG Full Leather Ball Cricket Kit (Bat, Pads, Helmet)",
                "category_slug": "sports-equipment",
                "owner_email": "arjun.kumar@rentease.in",
                "brand": "SG",
                "condition": "Good",
                "daily_price": 250.0,
                "weekly_price": 1400.0,
                "monthly_price": 4000.0,
                "security_deposit": 1500.0,
                "location": "Tarnaka, Hyderabad - 500007",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1531415074968-036ba1b575da?auto=format&fit=crop&w=800&q=80",
                "description": "Full adult cricket kit including English/Kashmir Willow bat, batting pads, leather gloves, steel-grill helmet, thigh pad, and wheeled kit bag for weekend corporate matches.",
                "specifications": "SG Full-Size Short Handle Bat\nBatting Pads, Gloves & Thigh Guard\nImpact-Resistant Cricket Helmet\nWheeled Kit Bag Included",
                "demo_review": ("Used for our office corporate cricket tournament near Tarnaka. Great gear!", "sai.kiran@rentease.in", "Madhapur")
            },
            {
                "legacy_title": "Yonex Astrox 99 Pro Badminton Rackets Pair + Portable Net",
                "title": "Yonex Badminton Racket Set (2 Rackets + Shuttlecocks)",
                "category_slug": "sports-equipment",
                "owner_email": "akash.reddy@rentease.in",
                "brand": "Yonex",
                "condition": "Like New",
                "daily_price": 100.0,
                "weekly_price": 550.0,
                "monthly_price": 1500.0,
                "security_deposit": 800.0,
                "location": "Miyapur, Hyderabad - 500049",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1626224583764-f87db24ac4ea?auto=format&fit=crop&w=800&q=80",
                "description": "Pair of Yonex Graphite badminton rackets strung at 24 lbs along with Mavis 350 shuttlecocks and a portable carry bag.",
                "specifications": "2x Yonex Graphite Rackets\n1x Tube Yonex Mavis 350 Shuttles\nNon-slip Grip Tapes Applied\nFull Cover Carry Bag",
                "demo_review": ("Great tension on the rackets, super convenient for weekend indoor courts.", "sandeep.goud@rentease.in", "Miyapur")
            },
            {
                "legacy_title": "Adidas FIFA World Cup Pro Official Match Ball",
                "title": "Nivia / Adidas FIFA Pro Turf Football + Pump",
                "category_slug": "sports-equipment",
                "owner_email": "akash.reddy@rentease.in",
                "brand": "Nivia",
                "condition": "Brand New",
                "daily_price": 80.0,
                "weekly_price": 450.0,
                "monthly_price": 1200.0,
                "security_deposit": 500.0,
                "location": "Mehdipatnam, Hyderabad - 500028",
                "city": "Hyderabad, Telangana",
                "rating": 4.8,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1579952363873-27f3bade9f55?auto=format&fit=crop&w=800&q=80",
                "description": "Size-5 match-grade turf football with air pump and 10 training cones for 5-a-side turf matches.",
                "specifications": "Size 5 Official Match Weight\nWater-Resistant Thermobonded PU\nIncludes Air Pump & Needle\n10 Marking Cones Included",
                "demo_review": ("Perfect grip for AstroTurf matches in Mehdipatnam.", "sai.kiran@rentease.in", "Madhapur")
            },

            # BOOKS
            {
                "legacy_title": "Computer Science Core Fundamentals (Algorithms, Networks & OS)",
                "title": "GATE CS / ECE Complete Preparation Books Bundle",
                "category_slug": "books",
                "owner_email": "arjun.kumar@rentease.in",
                "brand": "Made Easy & Standard Authors",
                "condition": "Like New",
                "daily_price": 50.0,
                "weekly_price": 280.0,
                "monthly_price": 800.0,
                "security_deposit": 500.0,
                "location": "Ameerpet, Hyderabad - 500016",
                "city": "Hyderabad, Telangana",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1497633762265-9d179a990aa6?auto=format&fit=crop&w=800&q=80",
                "description": "Complete GATE preparation set including CLRS Algorithms, Galvin Operating Systems, Tanenbaum Networks, and 30 Years Solved Question Bank.",
                "specifications": "6 Hardcover / Paperback Textbooks\n30 Years GATE Topic-wise Solved Papers\nEngineering Mathematics & Aptitude Guide\nClean pages with no pen markings",
                "demo_review": ("Saved thousands on new books during my GATE revision month in Ameerpet.", "ananya.rao@rentease.in", "Kukatpally")
            },
            {
                "legacy_title": "Comprehensive GRE / GMAT Prep Master Collection (Manhattan Prep)",
                "title": "Competitive Exam Book Set (UPSC, SSC & Banking)",
                "category_slug": "books",
                "owner_email": "arjun.kumar@rentease.in",
                "brand": "Laxmikanth, Spectrum & Arihant",
                "condition": "Good",
                "daily_price": 75.0,
                "weekly_price": 400.0,
                "monthly_price": 1100.0,
                "security_deposit": 700.0,
                "location": "Kompally, Hyderabad - 500014",
                "city": "Hyderabad, Telangana",
                "rating": 4.8,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1532012164546-f432f2e3777f?auto=format&fit=crop&w=800&q=80",
                "description": "Latest edition competitive exam set featuring Indian Polity (Laxmikanth), Modern History (Spectrum), Quantitative Aptitude, and Reasoning guides.",
                "specifications": "8 Latest-Edition Reference Books\nIncludes Practice Workbooks\nIdeal for TSPSC, UPSC, SSC CGL & Bank PO\nNeat condition",
                "demo_review": ("All latest editions included, very affordable monthly rental.", "ananya.rao@rentease.in", "Kukatpally")
            },

            # HOME APPLIANCES & SECONDARY CITIES
            {
                "legacy_title": "Dyson Purifier Hot+Cool HP07 Air Purifier & Heater",
                "title": "Dyson HEPA H13 Air Purifier (Covers 600 sq.ft)",
                "category_slug": "home-appliances",
                "owner_email": "rohit.sharma@rentease.in",
                "brand": "Dyson",
                "condition": "Like New",
                "daily_price": 350.0,
                "weekly_price": 2000.0,
                "monthly_price": 6000.0,
                "security_deposit": 3000.0,
                "location": "Koramangala, Bengaluru - 560034",
                "city": "Bengaluru, Karnataka",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1585338107529-13afc5f02586?auto=format&fit=crop&w=800&q=80",
                "description": "Captures 99.95% of dust, allergens, and PM2.5 particles. Quiet night mode and app control included.",
                "specifications": "True HEPA H13 Sealed Filter\n350-degree Oscillation\nReal-time AQI LCD Display\nRemote & App Controlled",
                "demo_review": ("Filter was brand new and helped hugely during renovation dust.", "kavya.nair@rentease.in", "Hitech City")
            },
            {
                "legacy_title": "DJI Mini 3 Pro Drone with Fly More Combo Plus",
                "title": "DJI Mini 3 Pro 4K Drone with Fly More Combo",
                "category_slug": "cameras-photography",
                "owner_email": "rohit.sharma@rentease.in",
                "brand": "DJI",
                "condition": "Like New",
                "daily_price": 1200.0,
                "weekly_price": 6800.0,
                "monthly_price": 20000.0,
                "security_deposit": 10000.0,
                "location": "Indiranagar, Bengaluru - 560038",
                "city": "Bengaluru, Karnataka",
                "rating": 5.0,
                "review_count": 1,
                "is_featured": True,
                "primary_image": "https://images.unsplash.com/photo-1508614589041-895b88991e3e?auto=format&fit=crop&w=800&q=80",
                "description": "Under-249g nano category drone with 4K HDR vertical/horizontal video, obstacle sensors, and 3 batteries giving 120+ mins total flight time.",
                "specifications": "4K/60fps HDR Camera (48MP Photos)\n3 Intelligent Flight Batteries + Hub\nDJI RC Screen Remote\nCarrying Bag & Extra Propellers",
                "demo_review": ("Fantastic footage quality and batteries lasted all day!", "sai.kiran@rentease.in", "Madhapur")
            },
            {
                "title": "Yamaha F310 Acoustic Guitar + Digital Tuner & Bag",
                "category_slug": "musical-instruments",
                "owner_email": "rohit.sharma@rentease.in",
                "brand": "Yamaha",
                "condition": "Like New",
                "daily_price": 220.0,
                "weekly_price": 1200.0,
                "monthly_price": 3500.0,
                "security_deposit": 2000.0,
                "location": "Adyar, Chennai - 600020",
                "city": "Chennai, Tamil Nadu",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1510915361894-db8b60106cb1?auto=format&fit=crop&w=800&q=80",
                "description": "Well-tuned Yamaha F310 dreadnought acoustic guitar with D'Addario strings, padded gig bag, capo, picks, and digital clip-on tuner.",
                "specifications": "Spruce Top & Meranti Back/Sides\nPadded Carry Bag & Guitar Strap\nDigital Tuner & Capo Included\nExtra Set of Strings",
                "demo_review": ("Crisp acoustic tone, loved playing it for our college fest!", "ananya.rao@rentease.in", "Kukatpally")
            },
            {
                "title": "JBL EON Party Sound System + Wireless Mics & LED Lights",
                "category_slug": "party-event-equipment",
                "owner_email": "divya.patel@rentease.in",
                "brand": "JBL Professional",
                "condition": "Good",
                "daily_price": 900.0,
                "weekly_price": 5000.0,
                "monthly_price": 15000.0,
                "security_deposit": 5000.0,
                "location": "Koregaon Park, Pune - 411001",
                "city": "Pune, Maharashtra",
                "rating": 4.9,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1470225620780-dba8ba36b745?auto=format&fit=crop&w=800&q=80",
                "description": "Complete house party & sangeet audio rig with 1000W powered speaker, tripod stand, 2 wireless UHF microphones, and RGB party laser light.",
                "specifications": "1000W Powered PA Speaker + Stand\n2 Wireless Microphones\nRGB Disco/Laser Light Bar\nBluetooth, Mixer & AUX Ready",
                "demo_review": ("Turned our rooftop party into a club! Super easy setup.", "harika.reddy@rentease.in", "Begumpet")
            },
            {
                "title": "GoPro Hero 12 Black Action Camera + Chest & Helmet Mounts",
                "category_slug": "cameras-photography",
                "owner_email": "priya.sharma@rentease.in",
                "brand": "GoPro",
                "condition": "Brand New",
                "daily_price": 450.0,
                "weekly_price": 2500.0,
                "monthly_price": 7500.0,
                "security_deposit": 4000.0,
                "location": "Bandra West, Mumbai - 400050",
                "city": "Mumbai, Maharashtra",
                "rating": 5.0,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1526170375885-4d8ecf77b99f?auto=format&fit=crop&w=800&q=80",
                "description": "Waterproof 5.3K action camera with HyperSmooth 6.0 stabilization, 2 Enduro batteries, floating grip, helmet mount, and 128GB SD card.",
                "specifications": "5.3K60 / 4K120 HDR Video\nWaterproof up to 33ft without housing\n2x Enduro Batteries + Dual Charger\nChest, Helmet & Tripod Mounts",
                "demo_review": ("Awesome stabilization on our Lonavala bike ride!", "rahul.varma@rentease.in", "Kondapur")
            },
            {
                "title": "Quechua 4-Person Waterproof Camping Tent + Sleeping Bags",
                "category_slug": "sports-equipment",
                "owner_email": "rahul.varma@rentease.in",
                "brand": "Decathlon Quechua",
                "condition": "Like New",
                "daily_price": 300.0,
                "weekly_price": 1600.0,
                "monthly_price": 4500.0,
                "security_deposit": 2000.0,
                "location": "MVP Colony, Visakhapatnam - 530017",
                "city": "Visakhapatnam, Andhra Pradesh",
                "rating": 4.8,
                "review_count": 1,
                "is_featured": False,
                "primary_image": "https://images.unsplash.com/photo-1504280390367-361c6d9f38f4?auto=format&fit=crop&w=800&q=80",
                "description": "Easy-pitch 4-person waterproof dome tent with 2 sleeping bags and rechargeable camping lantern. Ideal for Araku Valley and Ananthagiri trips.",
                "specifications": "4-Person Spacious Dome Tent (210x240cm)\n2000mm Waterproof Rainfly\n2x Sleeping Bags + Camping Lantern\nPacks into 6kg Carry Bag",
                "demo_review": ("Kept us completely dry and warm during our Araku weekend trip.", "sandeep.goud@rentease.in", "Miyapur")
            }
        ]

        for idata in items_data:
            cat = category_map.get(idata["category_slug"])
            owner = user_map.get(idata["owner_email"])

            item = Item.query.filter_by(title=idata["title"]).first()
            if not item and idata.get("legacy_title"):
                item = Item.query.filter_by(title=idata["legacy_title"]).first()

            if not item:
                item = Item(
                    title=idata["title"],
                    description=idata["description"],
                    brand=idata["brand"],
                    condition=idata["condition"],
                    specifications=idata["specifications"],
                    daily_price=idata["daily_price"],
                    weekly_price=idata["weekly_price"],
                    monthly_price=idata["monthly_price"],
                    security_deposit=idata["security_deposit"],
                    location=idata["location"],
                    city=idata["city"],
                    rating=idata["rating"],
                    review_count=idata["review_count"],
                    is_available=True,
                    is_featured=idata["is_featured"],
                    primary_image=idata["primary_image"],
                    category_id=cat.id if cat else None,
                    owner_id=owner.id if owner else 1
                )
                db.session.add(item)
                db.session.flush()

                img = ItemImage(item_id=item.id, image_url=idata["primary_image"], is_primary=True, caption=item.title)
                db.session.add(img)
            else:
                item.title = idata["title"]
                item.description = idata["description"]
                item.brand = idata["brand"]
                item.condition = idata["condition"]
                item.specifications = idata["specifications"]
                item.daily_price = idata["daily_price"]
                item.weekly_price = idata["weekly_price"]
                item.monthly_price = idata["monthly_price"]
                item.security_deposit = idata["security_deposit"]
                item.location = idata["location"]
                item.city = idata["city"]
                item.rating = idata["rating"]
                item.is_featured = idata["is_featured"]
                item.primary_image = idata["primary_image"]
                if cat:
                    item.category_id = cat.id
                if owner:
                    item.owner_id = owner.id

                # Update primary ItemImage url if present
                first_img = item.images.first()
                if first_img:
                    first_img.image_url = idata["primary_image"]
                    first_img.caption = item.title
                else:
                    db.session.add(ItemImage(item_id=item.id, image_url=idata["primary_image"], is_primary=True, caption=item.title))

            # Ensure Demo Review is populated cleanly without duplicating
            if idata.get("demo_review"):
                rev_comment, rev_email, rev_loc = idata["demo_review"]
                reviewer = user_map.get(rev_email) or user_map.get("sai.kiran@rentease.in")
                # Remove old non-booking generic seeded reviews so we replace cleanly with Indian demo reviews
                old_seed_reviews = Review.query.filter(
                    Review.item_id == item.id,
                    Review.booking_id.is_(None)
                ).all()
                if old_seed_reviews:
                    for old_r in old_seed_reviews:
                        old_r.comment = rev_comment
                        old_r.reviewer_id = reviewer.id
                        old_r.is_demo = True
                        old_r.reviewer_location = rev_loc
                        old_r.rating = 5
                        break
                    for extra_r in old_seed_reviews[1:]:
                        db.session.delete(extra_r)
                else:
                    db.session.add(Review(
                        item_id=item.id,
                        reviewer_id=reviewer.id,
                        rating=5,
                        comment=rev_comment,
                        is_demo=True,
                        reviewer_location=rev_loc,
                        review_type="item"
                    ))
                item.review_count = max(1, Review.query.filter_by(item_id=item.id).count())

        db.session.commit()
        seed_demo_chat_in_context()
        print(f"Seeding complete! Categories: {Category.query.count()}, Items: {Item.query.count()}, Users: {User.query.count()}")


def _find_catalog_item(keywords):
    """Find a realistic catalog item matching any keyword cleanly without creating duplicate items."""
    for kw in keywords:
        match = Item.query.filter(Item.title.ilike(f"%{kw}%")).first()
        if match:
            return match
    return Item.query.order_by(Item.id.asc()).first()


def seed_demo_chat_in_context():
    """Idempotently seed sample Indian profiles and realistic rental conversations (internally is_demo=True)."""
    with current_app.app_context():
        db.create_all()

        demo_users_spec = [
            {
                "username": "Ravinder Rao",
                "email": "ravinder.rao@demo.rentease.in",
                "phone_number": "+91 98480 41101",
                "role": "renter",
                "location": "Hitech City, Hyderabad - 500081",
                "bio": "Photographer and weekend creator based in Hitech City.",
                "minutes_ago": 2,
            },
            {
                "username": "Akshaya Sharma",
                "email": "akshaya.sharma@demo.rentease.in",
                "phone_number": "+91 98490 51101",
                "role": "owner",
                "location": "Madhapur, Hyderabad - 500081",
                "bio": "Sharing camera kits, lenses, and accessories in Madhapur.",
                "minutes_ago": 1,
            },
            {
                "username": "Srinivas Goud",
                "email": "srinivas.goud@demo.rentease.in",
                "phone_number": "+91 98480 41102",
                "role": "renter",
                "location": "Kukatpally, Hyderabad - 500072",
                "bio": "Commuter renting two-wheelers across Hyderabad.",
                "minutes_ago": 5,
            },
            {
                "username": "Harika Reddy",
                "email": "harika.reddy@demo.rentease.in",
                "phone_number": "+91 98490 51102",
                "role": "owner",
                "location": "Kukatpally, Hyderabad - 500072",
                "bio": "Lending scooters and mobility gear near KPHB Metro.",
                "minutes_ago": 3,
            },
            {
                "username": "Maheshwari Devi",
                "email": "maheshwari.devi@demo.rentease.in",
                "phone_number": "+91 98480 41103",
                "role": "renter",
                "location": "Kondapur, Hyderabad - 500084",
                "bio": "Event organizer renting presentation and AV gear.",
                "minutes_ago": 34,
            },
            {
                "username": "Kiran Kumar",
                "email": "kiran.kumar@demo.rentease.in",
                "phone_number": "+91 98490 51103",
                "role": "owner",
                "location": "Gachibowli, Hyderabad - 500032",
                "bio": "Offering Full HD projectors and event audio setups.",
                "minutes_ago": 22,
            },
            {
                "username": "Kavya Nair",
                "email": "kavya.nair@demo.rentease.in",
                "phone_number": "+91 98480 41104",
                "role": "renter",
                "location": "Banjara Hills, Hyderabad - 500034",
                "bio": "Product manager renting laptops and remote work accessories.",
                "minutes_ago": 58,
            },
            {
                "username": "Rahul Varma",
                "email": "rahul.varma@demo.rentease.in",
                "phone_number": "+91 98490 51104",
                "role": "owner",
                "location": "Madhapur, Hyderabad - 500081",
                "bio": "Providing laptops, monitors, and office setups in Madhapur.",
                "minutes_ago": 41,
            },
            {
                "username": "Ananya Patel",
                "email": "ananya.patel@demo.rentease.in",
                "phone_number": "+91 98480 41105",
                "role": "renter",
                "location": "Begumpet, Hyderabad - 500016",
                "bio": "Architect renting study furniture and work desks.",
                "minutes_ago": 110,
            },
            {
                "username": "Sneha Iyer",
                "email": "sneha.iyer@demo.rentease.in",
                "phone_number": "+91 98490 51105",
                "role": "owner",
                "location": "Jubilee Hills, Hyderabad - 500033",
                "bio": "Home studio owner sharing furniture and WFH tables.",
                "minutes_ago": 85,
            },
        ]

        expected_emails = {spec["email"] for spec in demo_users_spec}

        # Safely clean up only deprecated sample chat records without touching any real users or chats
        obsolete_demo_users = User.query.filter(
            User.is_demo.is_(True),
            User.email.notin_(expected_emails),
        ).all()
        if obsolete_demo_users:
            obsolete_ids = [u.id for u in obsolete_demo_users]
            obsolete_convs = Conversation.query.filter(
                Conversation.is_demo.is_(True),
                db.or_(Conversation.renter_id.in_(obsolete_ids), Conversation.owner_id.in_(obsolete_ids)),
            ).all()
            for oc in obsolete_convs:
                db.session.delete(oc)
            db.session.flush()
            for ou in obsolete_demo_users:
                db.session.delete(ou)
            db.session.flush()

        now = datetime.utcnow()
        demo_map = {}
        for spec in demo_users_spec:
            user = User.query.filter_by(email=spec["email"]).first()
            if not user:
                user = User(
                    username=spec["username"],
                    email=spec["email"],
                    phone_number=spec["phone_number"],
                    password_hash=None,
                    auth_provider="demo",
                    role=spec["role"],
                    location=spec["location"],
                    bio=spec["bio"],
                    is_active=True,
                    is_verified=True,
                    is_demo=True,
                    last_seen=now - timedelta(minutes=spec["minutes_ago"]),
                )
                db.session.add(user)
                db.session.flush()
            else:
                user.username = spec["username"]
                user.role = spec["role"]
                user.location = spec["location"]
                user.password_hash = None
                user.is_demo = True
                user.is_verified = True
                if not user.last_seen:
                    user.last_seen = now - timedelta(minutes=spec["minutes_ago"])
            demo_map[spec["email"]] = user

        conversations_spec = [
            {
                "renter": "ravinder.rao@demo.rentease.in",
                "owner": "akshaya.sharma@demo.rentease.in",
                "item_keywords": ["DSLR Camera", "Sony Alpha", "Camera"],
                "messages": [
                    ("renter", "Hi, is the Sony Alpha camera available for this weekend?", 42, True),
                    ("owner", "Yes, it is available. How many days would you like to rent it?", 35, True),
                    ("renter", "I need it for two days. Can I pick it up on Saturday morning?", 10, False),
                ],
            },
            {
                "renter": "srinivas.goud@demo.rentease.in",
                "owner": "harika.reddy@demo.rentease.in",
                "item_keywords": ["Scooter", "Activa", "Bicycle"],
                "messages": [
                    ("renter", "Hello, is the scooter available for tomorrow?", 145, True),
                    ("owner", "Yes, it is available. The pickup location is Kukatpally.", 132, True),
                    ("renter", "Great, what is the security deposit and earliest pickup time?", 125, True),
                    ("owner", "₹2,000 refundable deposit, and you can collect it near KPHB Metro from 9:00 AM.", 90, True),
                ],
            },
            {
                "renter": "maheshwari.devi@demo.rentease.in",
                "owner": "kiran.kumar@demo.rentease.in",
                "item_keywords": ["Projector", "Speaker"],
                "messages": [
                    ("renter", "Can you please share the projector specifications?", 75, True),
                    ("owner", "Sure! It supports Full HD resolution and is suitable for presentations.", 24, False),
                ],
            },
            {
                "renter": "kavya.nair@demo.rentease.in",
                "owner": "rahul.varma@demo.rentease.in",
                "item_keywords": ["Laptop", "HP Laptop"],
                "messages": [
                    ("renter", "Hi Rahul, can I book the laptop for a 7-day weekly plan starting Monday?", 340, True),
                    ("owner", "Hi Kavya! Yes, weekly rate is ₹3,000 including charger and protective sleeve.", 325, True),
                    ("renter", "Works for me. Does Madhapur Metro Gate 2 at 10 AM suit you for pickup?", 315, True),
                    ("owner", "Yes, 10 AM at Madhapur Metro works perfectly. See you then!", 290, False),
                ],
            },
            {
                "renter": "ananya.patel@demo.rentease.in",
                "owner": "sneha.iyer@demo.rentease.in",
                "item_keywords": ["Study Table", "Office Chair", "Sofa"],
                "messages": [
                    ("renter", "Hello Sneha, does the study table fit inside a hatchback cab?", 1490, True),
                    ("owner", "Yes! The frame folds flat easily, and pickup is at Jubilee Hills Road No. 36.", 1465, True),
                    ("renter", "Thank you! Just dropped it back on Sunday evening as scheduled.", 1420, True),
                    ("owner", "Received in great condition, Ananya! Refundable deposit has been processed.", 1405, True),
                ],
            },
        ]

        for cspec in conversations_spec:
            renter = demo_map[cspec["renter"]]
            owner = demo_map[cspec["owner"]]
            item = _find_catalog_item(cspec["item_keywords"])

            existing = Conversation.query.filter_by(
                renter_id=renter.id,
                owner_id=owner.id,
                is_demo=True,
            ).first()

            if not existing:
                existing = Conversation(
                    renter_id=renter.id,
                    owner_id=owner.id,
                    item_id=item.id if item else None,
                    is_demo=True,
                    created_at=now - timedelta(minutes=cspec["messages"][0][2]),
                    updated_at=now - timedelta(minutes=cspec["messages"][-1][2]),
                )
                db.session.add(existing)
                db.session.flush()
            elif item and existing.item_id != item.id:
                existing.item_id = item.id

            if existing.messages.count() == 0:
                latest_ts = now
                for sender_role, text, mins_ago, is_read_flag in cspec["messages"]:
                    msg_time = now - timedelta(minutes=mins_ago)
                    latest_ts = msg_time
                    sender_id = renter.id if sender_role == "renter" else owner.id
                    db.session.add(Message(
                        conversation_id=existing.id,
                        sender_id=sender_id,
                        content=text,
                        status="read" if is_read_flag else "delivered",
                        is_read=is_read_flag,
                        is_demo=True,
                        delivered_at=msg_time,
                        read_at=msg_time if is_read_flag else None,
                        created_at=msg_time,
                    ))
                existing.updated_at = latest_ts

        db.session.commit()


def seed_database():
    if has_app_context():
        seed_database_in_context()
        return
    from app import create_app
    app = create_app()
    with app.app_context():
        seed_database_in_context()


if __name__ == "__main__":
    seed_database()
